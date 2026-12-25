"""9.22: the dealer's own file at an address: settings, history and «Оновити зараз»."""
from functools import partial

from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from core.modules import module_enabled
from users.permissions import IsVerifiedDealer

from . import dealer_feed
from .models import DealerFeed, DealerFeedRun, DealerFeedTrigger
from .submission import SUBMIT_PERMISSIONS
from .tasks import run_dealer_feed

RUNS_SHOWN = 10
CONFIRM_NEEDED = 'Без цієї відмітки оновлення з файлу не працює.'
NO_FEED = 'Спочатку додайте адресу файлу.'
SWITCHED_OFF = 'Оновлення з файлу вимкнув адміністратор. Напишіть у підтримку.'
RUNNING = 'Оновлення вже триває.'
_CONFIRMATIONS = ('owns_file', 'agreed_to_rules', 'legal_confirmed')


class FeedProblemSerializer(serializers.Serializer):
    row = serializers.IntegerField(allow_null=True)
    title = serializers.CharField(allow_blank=True)
    status = serializers.ChoiceField(choices=['duplicate', 'error'])
    errors = serializers.ListField(child=serializers.DictField(child=serializers.CharField(allow_blank=True)))


class FeedRunSerializer(serializers.ModelSerializer):
    row_errors = FeedProblemSerializer(many=True)

    class Meta:
        model = DealerFeedRun
        fields = ['id', 'trigger', 'status', 'started_at', 'finished_at', 'error', 'total', 'created', 'updated',
                  'hidden', 'submitted', 'waiting_photos', 'problems', 'row_errors']


class FeedSerializer(serializers.ModelSerializer):
    running = serializers.SerializerMethodField()

    class Meta:
        model = DealerFeed
        fields = ['url', 'submit_new', 'confirmed_at', 'paused', 'switched_off', 'running', 'next_run_at']

    def get_running(self, obj) -> bool:
        return dealer_feed.is_running(obj)


class MyFeedSerializer(serializers.Serializer):
    feed = FeedSerializer(allow_null=True)
    runs = FeedRunSerializer(many=True)


class FeedInputSerializer(serializers.Serializer):
    """The declarations of the ordinary form are given for every car the file will ever bring."""
    url = serializers.CharField(max_length=1000, error_messages={
        'required': dealer_feed.ADDRESS_FORMAT, 'blank': dealer_feed.ADDRESS_FORMAT})
    submit_new = serializers.BooleanField(default=False)
    owns_file = serializers.BooleanField(default=False)
    agreed_to_rules = serializers.BooleanField(default=False)
    legal_confirmed = serializers.BooleanField(default=False)

    def validate_url(self, value):
        if error := dealer_feed.address_error(value):
            raise serializers.ValidationError(error)
        return value

    def validate(self, attrs):
        if missing := {name: [CONFIRM_NEEDED] for name in _CONFIRMATIONS if not attrs[name]}:
            raise serializers.ValidationError(missing)
        return attrs


class _FeedView(APIView):
    throttle_classes = [UserRateThrottle]

    def get_permissions(self):
        classes = [permissions.IsAuthenticated, IsVerifiedDealer]
        if self.request.method in ('PUT', 'POST'):  # looking at the feed and removing it is always possible
            classes += SUBMIT_PERMISSIONS
        return [permission() for permission in classes]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not module_enabled('dealer_feed'):
            raise Http404

    def answer(self, request, code=status.HTTP_200_OK):
        feed = DealerFeed.objects.filter(user=request.user).first()
        runs = feed.runs.all()[:RUNS_SHOWN] if feed else []
        return Response(MyFeedSerializer({'feed': feed, 'runs': runs}).data, status=code)


class MyFeedView(_FeedView):
    @extend_schema(tags=['local'], summary='Мій файл для оновлення оголошень і останні оновлення',
                   responses=MyFeedSerializer)
    def get(self, request):
        return self.answer(request)

    @extend_schema(tags=['local'], summary='Додати або змінити адресу файлу', request=FeedInputSerializer,
                   responses=MyFeedSerializer)
    def put(self, request):
        serializer = FeedInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        dealer_feed.save_feed(
            request.user, serializer.validated_data['url'], serializer.validated_data['submit_new'], request)
        return self.answer(request)

    @extend_schema(tags=['local'], summary='Прибрати файл (оголошення залишаються)', responses={204: None, 409: OpenApiResponse(description=SWITCHED_OFF)})
    def delete(self, request):
        try:
            deleted = dealer_feed.delete_feed(request.user, request)
        except dealer_feed.FeedSwitchedOff:
            return Response({'detail': SWITCHED_OFF}, status=status.HTTP_409_CONFLICT)
        if not deleted:
            raise Http404
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyFeedRunView(_FeedView):
    throttle_classes = [UserRateThrottle, ScopedRateThrottle]
    throttle_scope = 'listing_feed_run'

    @extend_schema(tags=['local'], summary='Оновити оголошення з файлу зараз', request=None,
                   responses={202: MyFeedSerializer})
    def post(self, request):
        feed = DealerFeed.objects.filter(user=request.user).first()
        if feed is None:
            raise ValidationError({'detail': NO_FEED})
        if feed.switched_off:
            raise ValidationError({'detail': SWITCHED_OFF})
        if dealer_feed.is_running(feed):
            raise ValidationError({'detail': RUNNING})
        transaction.on_commit(partial(run_dealer_feed.delay, feed.pk, DealerFeedTrigger.MANUAL.value))
        return self.answer(request, status.HTTP_202_ACCEPTED)
