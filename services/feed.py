"""Feed of clients' requests to all masters (9.70): every state change goes through here.

Lock order, the same everywhere: account rows first (users.new_account.lock_users), then the request row.
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Exists, ExpressionWrapper, F, FloatField, OuterRef, Q, Subquery, Value
from django.db.models.functions import Cast, Coalesce
from django.utils import timezone

from audit.models import AuditAction
from audit.services import log_action
from messaging.models import ContactBlock
from messaging.services import block_refusal
from reports.models import Report
from users.new_account import check_new_offer, check_new_open_request, lock_users

from . import notify
from .models import (
    ALIVE_CHOSEN_STATUSES,
    MAX_REQUEST_PHOTOS,
    OPEN_REQUEST_STATUSES,
    FeedStatus,
    OfferStatus,
    OpenRequest,
    OpenRequestPhoto,
    ProProfile,
    RequestOffer,
    RequestStatus,
    ServiceRequest,
    VisitType,
)
from .workflow import TransitionError

MAX_OPEN_REQUESTS = 3
NO_OFFERS_AFTER = timedelta(hours=24)
# After the notice of the first offer, the client hears of new ones at most this often.
OFFER_NOTICE_INTERVAL = timedelta(hours=1)

# A master's average counts as much as the reviews behind it: PRIOR_REVIEWS imaginary reviews of PRIOR_RATING
# are added to every master, so one «5» does not beat forty «4.9».
PRIOR_RATING = 4.0
PRIOR_REVIEWS = 5
_WEIGHTED_RATING = ExpressionWrapper(
    (Cast(Coalesce('master__rating_avg', Value(0)), FloatField()) * F('master__rating_count')
     + Value(PRIOR_RATING * PRIOR_REVIEWS))
    / (F('master__rating_count') + Value(PRIOR_REVIEWS)),
    output_field=FloatField(),
)
_BY_MERIT = (_WEIGHTED_RATING.desc(), '-master__jobs_done_count', 'created_at', 'pk')
# The orders of the client's list of offers; every one ends with pk, so pages never overlap.
OFFER_ORDERS = {
    'recommended': ('-master__is_verified', *_BY_MERIT),
    'rating': _BY_MERIT,
    'price': ('price_uah', *_BY_MERIT),
    'newest': ('-created_at', '-pk'),
}
DEFAULT_OFFER_ORDER = 'recommended'

CLOSED_TEXT = 'Заявку вже закрито.'
DAILY_LIMIT_TEXT = 'За добу можна опублікувати не більше {limit} заявок. Спробуйте завтра.'
TOO_MANY_OPEN_TEXT = f'Одночасно можна мати не більше {MAX_OPEN_REQUESTS} відкритих заявок. Закрийте одну з них.'
ALREADY_OFFERED_TEXT = 'Ви вже відгукнулися на цю заявку.'
MAX_WITHDRAWN_OFFERS = 2  # answering anew puts the offer on top of «newest»: not a free way to stay there
TOO_MANY_WITHDRAWN_TEXT = 'Ви вже двічі відкликали відгук на цю заявку.'
NOT_WITHDRAWABLE_TEXT = 'Відкликати можна лише відгук, який ще чекає на рішення.'
OFFER_GONE_TEXT = 'Цей відгук уже недоступний.'
EXTENDED_TEXT = 'Заявку вже продовжували.'
TOO_MANY_PHOTOS_TEXT = f'Не більше {MAX_REQUEST_PHOTOS} фото в заявці.'
REPORTED_PHOTO_TEXT = 'На заявку є скарга: фото не можна прибрати, доки її не розгляне модератор.'


def blocked_with(user_id: int, field: str) -> Q:
    """Rows whose account in `field` has a personal block with `user_id`, in either direction."""
    return (
        Q(**{f'{field}__in': ContactBlock.objects.filter(blocker_id=user_id).values('blocked_id')})
        | Q(**{f'{field}__in': ContactBlock.objects.filter(blocked_id=user_id).values('blocker_id')})
    )


def live_requests():
    """Open, in time, not hidden, of a live account: what may still receive offers."""
    return OpenRequest.objects.filter(
        status=FeedStatus.OPEN, expires_at__gt=timezone.now(), hidden_at__isnull=True,
        author__is_active=True, author__deleted_at__isnull=True, author__deletion_scheduled_at__isnull=True,
    )


def visible_to(profile):
    """Requests a published master may see and answer, in any city."""
    requests = (
        live_requests()
        .filter(category__in=profile.services.values('category'))
        .exclude(author_id=profile.user_id)
        .exclude(blocked_with(profile.user_id, 'author_id'))
    )
    if not profile.works_on_site:
        requests = requests.exclude(visit=VisitType.TO_CLIENT)
    return requests


def in_city(requests, profile, city_id=None):
    """The chosen city; without one, the master's own plus, for a travelling master, calls within the region."""
    if city_id is not None:
        return requests.filter(city_id=city_id)
    near = Q(city_id=profile.city_id)
    if profile.works_on_site and profile.region_id:
        near |= Q(visit=VisitType.TO_CLIENT, city__region_id=profile.region_id)
    return requests.filter(near)


def unseen_count(profile) -> int:
    """Live requests in the master's own feed, published since he last opened it and not answered by him."""
    requests = in_city(visible_to(profile), profile).exclude(
        Exists(RequestOffer.objects.filter(request=OuterRef('pk'), master=profile)))
    if profile.feed_seen_at:
        requests = requests.filter(created_at__gt=profile.feed_seen_at)
    return requests.count()


def mark_feed_seen(profile) -> None:
    # A queryset update: opening the feed is not an edit of the profile.
    ProProfile.objects.filter(pk=profile.pk).update(feed_seen_at=timezone.now())


def visible_offers():
    """Offers the client can see: not withdrawn, of a published master, no personal block between them."""
    blocked = ContactBlock.objects.filter(
        Q(blocker_id=OuterRef('request__author_id'), blocked_id=OuterRef('master__user_id'))
        | Q(blocker_id=OuterRef('master__user_id'), blocked_id=OuterRef('request__author_id')),
    )
    return (
        RequestOffer.objects.exclude(status=OfferStatus.WITHDRAWN)
        .filter(master__in=ProProfile.objects.public()).exclude(Exists(blocked))
    )


def visible_photos(user):
    """Photos of the caller's own requests, of requests he may answer as a master and of those he was chosen for."""
    chosen = RequestOffer.objects.filter(
        master__in=ProProfile.objects.public().filter(user=user), status=OfferStatus.CHOSEN,
        request__hidden_at__isnull=True, request__service_request__status__in=ALIVE_CHOSEN_STATUSES,
    ).exclude(blocked_with(user.pk, 'request__author_id'))
    allowed = Q(request__author=user) | Q(request__in=chosen.values('request'))
    profile = ProProfile.objects.public().filter(user=user).first()
    if profile is not None:
        allowed |= Q(request__in=visible_to(profile).values('pk'))
    return OpenRequestPhoto.objects.filter(allowed)


@transaction.atomic
def add_photo(request_id, image, thumbnail) -> OpenRequestPhoto:
    # Parallel uploads queue on the request, so the limit is counted on what is really there.
    open_request = _locked(request_id)
    _ensure_live(open_request)
    if open_request.photos.count() >= MAX_REQUEST_PHOTOS:
        raise TransitionError(TOO_MANY_PHOTOS_TEXT)
    return OpenRequestPhoto.objects.create(request=open_request, image=image, thumbnail=thumbnail)


@transaction.atomic
def remove_photo(photo) -> None:
    """The author takes a photo back, but not while a moderator still has to look at the request."""
    _locked(photo.request_id)
    if Report.objects.filter(open_request=photo.request_id, status=Report.Status.NEW).exists():
        raise TransitionError(REPORTED_PHOTO_TEXT)
    photo.delete()


def with_offers_count(requests):
    """`offers_count`: visible offers. A subquery, so joins do not multiply it."""
    offers = (
        visible_offers().filter(request=OuterRef('pk'))
        .order_by().values('request').annotate(total=Count('pk')).values('total')
    )
    return requests.annotate(offers_count=Coalesce(Subquery(offers), 0))


@transaction.atomic
def create_open_request(author, data: dict) -> OpenRequest:
    from .tasks import notify_masters_of_open_request

    lock_users(author.pk)
    open_now = OpenRequest.objects.filter(author=author, status=FeedStatus.OPEN, expires_at__gt=timezone.now())
    if open_now.count() >= MAX_OPEN_REQUESTS:
        raise TransitionError(TOO_MANY_OPEN_TEXT)
    check_new_open_request(author)
    limit = settings.SERVICE_FEED_REQUESTS_PER_DAY
    day_ago = timezone.now() - timedelta(days=1)
    if limit and OpenRequest.objects.filter(author=author, created_at__gt=day_ago).count() >= limit:
        raise TransitionError(DAILY_LIMIT_TEXT.format(limit=limit))
    open_request = OpenRequest.objects.create(
        author=author, expires_at=timezone.now() + timedelta(days=data['lifetime_days']), **data,
    )
    # robust: a broker outage must not turn an already published request into a 500.
    transaction.on_commit(lambda: notify_masters_of_open_request.delay(open_request.pk), robust=True)
    return open_request


def _locked(request_id) -> OpenRequest:
    return OpenRequest.objects.select_for_update().get(pk=request_id)


def _locked_with_parties(request_id) -> OpenRequest:
    """For ending a request: the accounts of the author and of every master who offered, then the request."""
    user_ids = set(RequestOffer.objects.filter(request_id=request_id).values_list('master__user_id', flat=True))
    user_ids.add(OpenRequest.objects.values_list('author_id', flat=True).get(pk=request_id))
    lock_users(*user_ids)
    return _locked(request_id)


def _ensure_live(open_request):
    if (
        open_request.status != FeedStatus.OPEN or open_request.expires_at <= timezone.now()
        or open_request.hidden_at is not None
    ):
        raise TransitionError(CLOSED_TEXT)


@transaction.atomic
def extend(request_id, days: int) -> OpenRequest:
    """Once, by one to three days counted from the current end."""
    open_request = _locked(request_id)
    _ensure_live(open_request)
    if open_request.extended_at is not None:
        raise TransitionError(EXTENDED_TEXT)
    open_request.expires_at += timedelta(days=days)
    open_request.extended_at = timezone.now()
    open_request.warned_at = None  # the new end gets its own warning
    open_request.save(update_fields=['expires_at', 'extended_at', 'warned_at'])
    return open_request


def _turn_down(open_request, offers, *, quiet):
    """Mark the offers as not chosen; unless `quiet`, their masters get a notice on the site."""
    rows = list(offers.filter(status=OfferStatus.ACTIVE).values_list('pk', 'master__user_id'))
    RequestOffer.objects.filter(pk__in=[pk for pk, _ in rows]).update(
        status=OfferStatus.NOT_CHOSEN, updated_at=timezone.now())
    if not quiet:
        notify.offers_turned_down(open_request, [user_id for _, user_id in rows])


def _end(open_request, status, *, closed_at=None, quiet=False):
    """The caller holds the locks of _locked_with_parties."""
    open_request.status = status
    open_request.closed_at = closed_at or timezone.now()
    open_request.save(update_fields=['status', 'closed_at'])
    _turn_down(open_request, open_request.offers.all(), quiet=quiet)


@transaction.atomic
def close(request_id) -> OpenRequest:
    open_request = _locked_with_parties(request_id)
    if open_request.status != FeedStatus.OPEN:
        raise TransitionError(CLOSED_TEXT)
    _end(open_request, FeedStatus.CLOSED)
    return open_request


@transaction.atomic
def hide(request_id, actor, reason: str, *, http_request=None) -> bool:
    """A moderator takes a request out of the feed. False: it is hidden already."""
    open_request = OpenRequest.objects.select_related('category').select_for_update(of=('self',)).get(pk=request_id)
    if open_request.hidden_at is not None:
        return False
    open_request.hidden_at = timezone.now()
    open_request.hidden_by = actor
    open_request.hidden_reason = reason[:500]
    open_request.save(update_fields=['hidden_at', 'hidden_by', 'hidden_reason'])
    log_action(actor, AuditAction.OPEN_REQUEST_HIDE, open_request, reason=reason, request=http_request)
    notify.open_request_hidden(open_request)
    return True


@transaction.atomic
def create_offer(profile, open_request: OpenRequest, data: dict) -> RequestOffer:
    """`open_request` has already been found through visible_to(profile)."""
    lock_users(profile.user_id, open_request.author_id)
    open_request = _locked(open_request.pk)
    _ensure_live(open_request)
    refusal = block_refusal(profile.user_id, open_request.author_id)
    if refusal:
        raise TransitionError(refusal)
    earlier = list(open_request.offers.filter(master=profile).values_list('status', flat=True))
    if any(status != OfferStatus.WITHDRAWN for status in earlier):
        raise TransitionError(ALREADY_OFFERED_TEXT)
    if len(earlier) >= MAX_WITHDRAWN_OFFERS:
        raise TransitionError(TOO_MANY_WITHDRAWN_TEXT)
    check_new_offer(profile.user)
    offer = RequestOffer.objects.create(request=open_request, master=profile, **data)
    if open_request.offers_notified_at is None:  # later offers wait for announce_new_offers
        open_request.offers_notified_at = timezone.now()
        open_request.save(update_fields=['offers_notified_at'])
        notify.offer_received(open_request)
    return offer


@transaction.atomic
def withdraw_offer(offer_id) -> RequestOffer:
    request_id = RequestOffer.objects.values_list('request_id', flat=True).get(pk=offer_id)
    _locked(request_id)
    offer = RequestOffer.objects.get(pk=offer_id)
    if offer.status != OfferStatus.ACTIVE:
        raise TransitionError(NOT_WITHDRAWABLE_TEXT)
    offer.status = OfferStatus.WITHDRAWN
    offer.save(update_fields=['status', 'updated_at'])
    return offer


@transaction.atomic
def choose_offer(client, request_id, offer_id, contact_phone: str) -> ServiceRequest:
    """The client takes one offer: an ordinary request to that master, with consent for him alone."""
    open_request = _locked_with_parties(request_id)
    offer = open_request.offers.select_related('master').get(pk=offer_id)
    if offer.status == OfferStatus.CHOSEN and open_request.service_request_id:
        return open_request.service_request  # a double tap: the choice is already made
    _ensure_live(open_request)
    master = offer.master
    offered = ProProfile.objects.public().filter(pk=master.pk, services__category_id=open_request.category_id)
    if offer.status != OfferStatus.ACTIVE or not offered.exists():
        raise TransitionError(OFFER_GONE_TEXT)
    refusal = block_refusal(client.pk, master.user_id)
    if refusal:
        raise TransitionError(refusal)

    service_request = _request_to_master(open_request, master, contact_phone)
    offer.status = OfferStatus.CHOSEN
    offer.save(update_fields=['status', 'updated_at'])
    open_request.service_request = service_request
    open_request.save(update_fields=['service_request'])
    _end(open_request, FeedStatus.CHOSEN)
    notify.offer_chosen(service_request)
    return service_request


def _request_to_master(open_request, master, contact_phone: str) -> ServiceRequest:
    """Accepted at once: the master has already said he takes the job. An open request to him is reused."""
    consent = {'contact_phone': contact_phone, 'consent_at': timezone.now(), 'status': RequestStatus.ACCEPTED}
    existing = ServiceRequest.objects.select_for_update().filter(
        author_id=open_request.author_id, master=master, category_id=open_request.category_id,
        status__in=OPEN_REQUEST_STATUSES,
    ).first()
    if existing is None:
        return ServiceRequest.objects.create(
            author_id=open_request.author_id, master=master, category_id=open_request.category_id,
            car_make=open_request.car_make, car_model=open_request.car_model, car_year=open_request.car_year,
            description=open_request.description, from_feed=True, **consent,
        )
    for name, value in consent.items():
        setattr(existing, name, value)
    existing.save(update_fields=[*consent, 'updated_at'])
    return existing


def masters_to_notify(open_request):
    """Published masters of the speciality in the city, plus travelling masters of the region for a call."""
    masters = (
        ProProfile.objects.public()
        .filter(services__category_id=open_request.category_id, notify_open_requests=True)
        .exclude(user_id=open_request.author_id)
        .exclude(blocked_with(open_request.author_id, 'user_id'))
    )
    here = Q(city_id=open_request.city_id)
    if open_request.visit == VisitType.TO_CLIENT:
        masters = masters.filter(works_on_site=True)
        here |= Q(region_id=open_request.city.region_id)
    return masters.filter(here)


# --- Periodic upkeep. Every step marks the row before it sends, so a repeated run sends nothing twice. ---

def expire_due(*, quiet=False):
    """`quiet`: close without any notice (the feed is switched off)."""
    for pk in list(OpenRequest.objects.filter(
            status=FeedStatus.OPEN, expires_at__lte=timezone.now()).values_list('pk', flat=True)):
        with transaction.atomic():
            open_request = _locked_with_parties(pk)
            # Extended or closed since the list was read.
            if open_request.status != FeedStatus.OPEN or open_request.expires_at > timezone.now():
                continue
            _end(open_request, FeedStatus.EXPIRED, closed_at=open_request.expires_at, quiet=quiet)
            # A one-day request ends before the daily "no answers" check reaches it.
            if not quiet and not visible_offers().filter(request=open_request).exists():
                _tell_no_offers(open_request.pk)


def warn_closing():
    soon = timezone.now() + timedelta(hours=settings.SERVICE_FEED_WARN_HOURS)
    due = live_requests().filter(warned_at__isnull=True, expires_at__lte=soon)
    for open_request in due.select_related('category'):
        with transaction.atomic():
            if OpenRequest.objects.filter(pk=open_request.pk, warned_at__isnull=True).update(warned_at=timezone.now()):
                notify.open_request_closing(open_request)


def _tell_no_offers(request_id):
    with transaction.atomic():
        marked = OpenRequest.objects.filter(
            pk=request_id, no_offers_notified_at__isnull=True, hidden_at__isnull=True,
        ).update(no_offers_notified_at=timezone.now())
        if marked:
            notify.open_request_without_offers(OpenRequest.objects.select_related('category').get(pk=request_id))


def remind_without_offers():
    unanswered = live_requests().filter(
        no_offers_notified_at__isnull=True, created_at__lte=timezone.now() - NO_OFFERS_AFTER,
    ).exclude(Exists(visible_offers().filter(request=OuterRef('pk'))))
    for pk in list(unanswered.values_list('pk', flat=True)):
        _tell_no_offers(pk)


def _unannounced_offers():
    """Offers that came after the last notice to the client. A master who had rung him once is not new."""
    rung_before = RequestOffer.objects.filter(
        request=OuterRef('request'), master=OuterRef('master'), status=OfferStatus.WITHDRAWN,
        created_at__lte=OuterRef('request__offers_notified_at'),
    )
    return visible_offers().filter(
        status=OfferStatus.ACTIVE, created_at__gt=F('request__offers_notified_at'),
    ).exclude(Exists(rung_before))


def announce_new_offers():
    """One notice with the number of new offers per request, however many masters have answered."""
    cutoff = timezone.now() - OFFER_NOTICE_INTERVAL
    due = live_requests().filter(
        Exists(_unannounced_offers().filter(request=OuterRef('pk'))), offers_notified_at__lte=cutoff,
    )
    for pk in list(due.values_list('pk', flat=True)):
        with transaction.atomic():
            # The request lock: an offer being saved right now is either counted here or left for the next run.
            open_request = (
                live_requests().select_for_update(of=('self',)).select_related('category')
                .filter(pk=pk, offers_notified_at__lte=cutoff).first()
            )
            if open_request is None:
                continue
            new_offers = _unannounced_offers().filter(request=open_request).count()
            if not new_offers:
                continue
            open_request.offers_notified_at = timezone.now()
            open_request.save(update_fields=['offers_notified_at'])
        notify.new_offers_received(open_request, new_offers)


@transaction.atomic
def erase_old_texts() -> int:
    """Free texts of requests closed longer ago than the retention period are erased."""
    cutoff = timezone.now() - timedelta(days=settings.SERVICE_FEED_RETENTION_DAYS)
    ids = list(OpenRequest.objects.filter(closed_at__lte=cutoff, text_erased_at__isnull=True)
               .exclude(status=FeedStatus.OPEN).values_list('pk', flat=True))
    RequestOffer.objects.filter(request_id__in=ids).update(text='')
    OpenRequestPhoto.objects.filter(request_id__in=ids).delete()
    # The copy made by the choice. A closed ServiceRequest has no closing date: its last change stands for it.
    ServiceRequest.objects.filter(from_feed=True, updated_at__lte=cutoff).exclude(
        status__in=OPEN_REQUEST_STATUSES,
    ).update(description='', car_make='', car_model='', car_year=None)
    return OpenRequest.objects.filter(pk__in=ids).update(
        description='', car_make='', car_model='', car_year=None, text_erased_at=timezone.now())
