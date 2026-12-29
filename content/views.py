from django.core.cache import cache
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    ARTICLE_CACHE_KEY,
    BLOG_CACHE_KEY,
    BLOG_POST_CACHE_KEY,
    CASES_CACHE_KEY,
    FAQ_CACHE_KEY,
    FAQ_PLACES,
    HOW_IT_WORKS_CACHE_KEY,
    PRICES_CACHE_KEY,
    Article,
    ArticleSlug,
    BlogPost,
    FaqItem,
    ImportCase,
    ImportStep,
    ServicePrice,
    has_draft_marker,
)
from .personal_data import find_personal_data
from .serializers import (
    ArticleSerializer,
    BlogCardSerializer,
    BlogPostSerializer,
    FaqItemSerializer,
    ImportCaseSerializer,
    ImportStepSerializer,
    ServicePriceSerializer,
)

CACHE_TTL = 300


def _publishable(qs, *fields):
    """Active records without the draft marker: protection in case a record was enabled
bypassing clean() (save/update/shell)."""
    return [o for o in qs.filter(is_active=True) if not has_draft_marker(*(getattr(o, f) for f in fields))]


class _PublicView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    # Public cached GET without personal data. Throttling is disabled: SSR of Next comes from one IP
    # (footer and pages on every render), the cache carries the load (TTL below). There is no request
    # limit for these addresses in Django or nginx.
    throttle_classes = []


class HowItWorksView(_PublicView):
    """GET /api/v1/content/how-it-works/ - active stages and FAQ; published=false if there are no stages."""

    def get(self, request):
        data = cache.get(HOW_IT_WORKS_CACHE_KEY)
        if data is None:
            steps = ImportStepSerializer(_publishable(ImportStep.objects.all(), *ImportStep.text_fields), many=True).data
            faq = FaqItemSerializer(_publishable(FaqItem.objects.all(), *FaqItem.text_fields), many=True).data
            data = {'published': bool(steps), 'steps': list(steps), 'faq': list(faq)}
            cache.set(HOW_IT_WORKS_CACHE_KEY, data, CACHE_TTL)
        return Response(data)


class FaqView(_PublicView):
    """GET /api/v1/content/faq/?place=calculator - FAQ with the show_on_calculator flag."""

    def get(self, request):
        place = request.query_params.get('place', '')
        if place not in FAQ_PLACES:
            return Response({'faq': []})
        key = FAQ_CACHE_KEY.format(place=place)
        data = cache.get(key)
        if data is None:
            items = _publishable(FaqItem.objects.filter(show_on_calculator=True), *FaqItem.text_fields)
            data = {'faq': list(FaqItemSerializer(items, many=True).data)}
            cache.set(key, data, CACHE_TTL)
        return Response(data)


class PriceListView(_PublicView):
    """GET /api/v1/content/prices/ - active rows of the open price list."""

    def get(self, request):
        data = cache.get(PRICES_CACHE_KEY)
        if data is None:
            rows = _publishable(ServicePrice.objects.all(), *ServicePrice.text_fields)
            data = {'results': list(ServicePriceSerializer(rows, many=True).data)}
            cache.set(PRICES_CACHE_KEY, data, CACHE_TTL)
        return Response(data)


class CaseListView(_PublicView):
    """GET /api/v1/content/cases/ - published «plan versus fact» cases."""

    def get(self, request):
        data = cache.get(CASES_CACHE_KEY)
        if data is None:
            # Consent is held by a DB constraint; personal data is rechecked in case clean() was bypassed.
            cases = [c for c in _publishable(ImportCase.objects.all(), *ImportCase.text_fields)
                     if not find_personal_data(c.title, c.comment)]
            data = {'results': list(ImportCaseSerializer(cases, many=True).data)}
            cache.set(CASES_CACHE_KEY, data, CACHE_TTL)
        return Response(data)


class ArticleView(_PublicView):
    """GET /api/v1/content/articles/<slug>/ - published explainer page, otherwise 404."""

    def get(self, request, slug):
        if slug not in ArticleSlug.values:
            raise NotFound()
        key = ARTICLE_CACHE_KEY.format(slug=slug)
        data = cache.get(key)
        if data is None:
            found = _publishable_article(slug)
            data = dict(ArticleSerializer(found).data) if found else {}
            cache.set(key, data, CACHE_TTL)
        if not data:
            raise NotFound()
        return Response(data)


def _publishable_article(slug):
    article = Article.objects.filter(slug=slug, is_published=True).first()
    return article if article and not has_draft_marker(article.title, article.body) else None


def _public_posts():
    return BlogPost.objects.filter(is_published=True, published_at__lte=timezone.now())


def _blog_cards():
    cards = cache.get(BLOG_CACHE_KEY)
    if cards is None:
        posts = [p for p in _public_posts() if not has_draft_marker(*(getattr(p, f) for f in p.text_fields))]
        cards = list(BlogCardSerializer(posts, many=True).data)
        cache.set(BLOG_CACHE_KEY, cards, CACHE_TTL)
    return cards


def _with_absolute_cover(data, request):
    # Cached without the request: the host of one visitor must not reach another.
    return {**data, 'cover': request.build_absolute_uri(data['cover']) if data['cover'] else None}


class BlogListView(_PublicView):
    """GET /api/v1/content/blog/ - published articles, newest first, paginated."""

    def get(self, request):
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(_blog_cards(), request, view=self)
        return paginator.get_paginated_response([_with_absolute_cover(c, request) for c in page])


class BlogPostView(_PublicView):
    """GET /api/v1/content/blog/<slug>/ - one published article, otherwise 404."""

    def get(self, request, slug):
        # The card list decides what is public, so unknown slugs never reach the cache.
        card = next((c for c in _blog_cards() if c['slug'] == slug), None)
        if card is None:
            raise NotFound()
        key = BLOG_POST_CACHE_KEY.format(slug=slug, updated_at=card['updated_at'])
        data = cache.get(key)
        if data is None:
            post = _public_posts().filter(slug=slug).first()
            if post is None:
                raise NotFound()
            data = dict(BlogPostSerializer(post).data)
            cache.set(key, data, CACHE_TTL)
        return Response(_with_absolute_cover(data, request))
