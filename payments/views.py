import logging
import uuid

from django.conf import settings
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.c2c import payments_enabled, payments_in_environment

from .liqpay_client import LiqPayNotConfigured, LiqPaySignatureError
from .models import Payment
from .providers import get_payment_provider, unavailable_response
from .serializers import LiqPayCheckoutSerializer, PaymentHistorySerializer, PaymentReceiptSerializer
from .services import apply_provider_answer, build_liqpay_urls, legacy_price_for

logger = logging.getLogger(__name__)

CALLBACK_NOT_CONFIGURED_DETAIL = 'Оплата не налаштована'
INVALID_BODY = {'detail': 'invalid'}  # does not reveal the reason for refusal (signature, format) or order_id


@extend_schema(
    tags=['payments'],
    summary='Create LiqPay checkout (old, closed by a flag)',
    description=(
        'Old shared checkout. Closed by `PAYMENTS_LEGACY_CHECKOUT_ENABLED=false` (404). When the flag is on: '
        'only own listing; price and currency are set by the server from `purpose` (there are no prices now,'
        ' answer 400), '
        '`amount`, `currency`, `server_url`, `result_url` from the request are ignored.\n\n'
        'The mode is set by `LIQPAY_MODE` (auto/real/sandbox/off); without keys the answer is 503.'
    ),
    responses={
        200: OpenApiResponse(description='checkout_url and form_data for the HTML form'),
        400: OpenApiResponse(description='Validation error or a purpose without a server price'),
        404: OpenApiResponse(description='Checkout closed by a flag, listing not found or belongs to another user'),
        503: OpenApiResponse(description='Payment is not configured or is off (LIQPAY_MODE)'),
    },
)
class LiqPayCheckoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        # F2: the old checkout (amount from the client) is closed by a flag; no Payment is created.
        # 6.7: PAYMENTS_ENABLED also closes it.
        if not settings.PAYMENTS_LEGACY_CHECKOUT_ENABLED or not payments_enabled():
            raise Http404
        serializer = LiqPayCheckoutSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        data = serializer.validated_data

        # Only own listing; someone else's and a non-existent one are indistinguishable (404).
        from listings.models import Listing
        listing = Listing.objects.filter(pk=data['listing_id'], seller=request.user).first()
        if listing is None:
            raise Http404

        price = legacy_price_for(data['purpose'])
        if price is None:
            return Response({'purpose': ['Для цього призначення немає серверної ціни.']},
                            status=status.HTTP_400_BAD_REQUEST)
        amount, currency = price

        provider = get_payment_provider()
        if not provider.is_configured():
            return unavailable_response()

        order_id = f'legacy-{uuid.uuid4().hex}'
        description = data['description']
        payment = Payment.objects.create(
            user=request.user,
            listing=listing,
            order_id=order_id,
            amount=amount,
            currency=currency,
            description=description,
            purpose=data['purpose'],
            status=Payment.Status.PENDING,
        )

        checkout = provider.create_checkout(
            order_id=order_id,
            amount=amount,
            currency=currency,
            description=description,
            **build_liqpay_urls(order_id),
        )

        return Response({
            'payment_id': payment.pk,
            'order_id': order_id,
            'checkout_url': checkout['checkout_url'],
            'form_data': checkout['form_data'],
            'sandbox': checkout['sandbox'],
        })


@method_decorator(csrf_exempt, name='dispatch')
@extend_schema(
    tags=['payments'],
    summary='LiqPay webhook (callback)',
    description=(
        'Accepts the POST callback from LiqPay after the payment.\n\n'
        'Checks the signature (SHA1 of private_key + data + private_key,'
        ' compared with `hmac.compare_digest`).\n\n'
        'The payment is locked while processing; `amount`, `currency`, `action` are checked against the'
        ' order '
        '(a mismatch means `failed`). `completed` is a final status, the effect is applied once.\n\n'
        '**csrf_exempt** — LiqPay does not send a CSRF token, protection is the signature.'
    ),
    responses={
        200: OpenApiResponse(description='OK; unknown order_id -> {"ok": false}'),
        400: OpenApiResponse(description='{"detail": "invalid"}: wrong signature or data'),
        503: OpenApiResponse(description='Payment is not configured (no key or LIQPAY_MODE=off)'),
    },
)
class LiqPayCallbackView(APIView):
    authentication_classes = []
    permission_classes = []
    # The callback is protected by the signature. Anon throttling (60/hour per IP) loses callbacks in a spike:
    # LiqPay sends from a narrow set of IPs.
    throttle_classes = []

    def post(self, request):
        if not isinstance(request.data, dict):
            return Response(INVALID_BODY, status=status.HTTP_400_BAD_REQUEST)
        data = request.POST.get('data') or request.data.get('data', '')
        signature = request.POST.get('signature') or request.data.get('signature', '')

        # 6.7 (minimum from 06-S1): without a configured provider there is nothing to check the signature with -
        # 503 before any DB access.
        # The callback is not closed by the C2C_*/PAYMENTS_ENABLED flags (Q17).
        provider = get_payment_provider()
        if not provider.is_configured():
            return Response({'detail': CALLBACK_NOT_CONFIGURED_DETAIL}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        if not data or not signature:
            return Response(INVALID_BODY, status=status.HTTP_400_BAD_REQUEST)

        try:
            decoded = provider.decode_callback(data, signature)
        except LiqPayNotConfigured:
            return Response({'detail': CALLBACK_NOT_CONFIGURED_DETAIL}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        except LiqPaySignatureError as exc:
            logger.warning('LiqPay callback: wrong signature (%s): %s', type(exc).__name__, exc)
            return Response(INVALID_BODY, status=status.HTTP_400_BAD_REQUEST)
        except Exception as exc:
            logger.error('LiqPay callback decode error (%s): %s', type(exc).__name__, exc)
            return Response(INVALID_BODY, status=status.HTTP_400_BAD_REQUEST)
        # Without a status it is not an answer: our own checkout form has the same signature and is seen by the payer.
        if not isinstance(decoded, dict) or not decoded.get('status'):
            return Response(INVALID_BODY, status=status.HTTP_400_BAD_REQUEST)

        order_id = str(decoded.get('order_id', ''))
        with transaction.atomic():
            # F3: the payment row is locked until processing ends; a parallel callback waits for it.
            payment = Payment.objects.select_for_update().filter(order_id=order_id).first()
            if payment is None:
                logger.warning('LiqPay callback: payment not found')
                return Response({'ok': False})
            return Response({'ok': True, 'status': apply_provider_answer(provider, payment, decoded)})


@extend_schema(
    tags=['payments'],
    summary='Public payment configuration',
    description='No secrets: `enabled` (PAYMENTS_ENABLED), `configured` (provider configured), `sandbox` (LIQPAY_SANDBOX).',
    responses={200: OpenApiResponse(description='{"enabled": bool, "configured": bool, "sandbox": bool}')},
)
class PaymentConfigView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        provider = get_payment_provider()
        return Response({
            'enabled': payments_enabled(),
            'configured': provider.is_configured(),
            'sandbox': provider.is_sandbox,
        })


@extend_schema(
    tags=['payments'],
    summary='Status of the own payment',
    description='Only the payment author (others get 404, anonymous 401). With PAYMENTS_ENABLED=false - 404.',
    responses={
        200: OpenApiResponse(description='status, purpose, amount, currency, tariff, local_listing_id, applied'),
        404: OpenApiResponse(description='No payment, a payment of another user, or payments disabled'),
    },
)
class PaymentStatusView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, order_id):
        if not payments_in_environment():  # open during a pause: the payer has to see the result
            raise Http404
        payment = Payment.objects.select_related('tariff').filter(order_id=order_id, user=request.user).first()
        if payment is None:
            raise Http404
        return Response({
            'status': payment.status,
            'purpose': payment.purpose,
            'amount': str(payment.amount),
            'currency': payment.currency,
            'tariff': payment.tariff.code if payment.tariff else None,
            'local_listing_id': payment.local_listing_id,
            'applied': payment.applied_at is not None,
        })


def _own_history(user):
    # only(): liqpay_raw is never loaded; select_related: no N+1 per row
    return (
        Payment.objects.filter(user=user)
        .select_related('tariff', 'local_listing')
        .only(
            'order_id', 'created_at', 'applied_at', 'purpose', 'description', 'amount', 'currency', 'status',
            'liqpay_status', 'user_id', 'tariff__name', 'local_listing__make', 'local_listing__model', 'local_listing__year',
            'local_listing__status',
        )
    )


@extend_schema(
    tags=['payments'],
    summary='History of own payments',
    description=(
        'Only payments of the author, newest first, paginated. The response has no LiqPay fields, email or keys. '
        'Anonymous - 401. With PAYMENTS_ENABLED=false - 404 (like the other payment endpoints).'
    ),
    responses={200: PaymentHistorySerializer(many=True), 404: OpenApiResponse(description='Payments disabled')},
)
class PaymentHistoryView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        if not payments_in_environment():  # open during a pause: the payer has to see the result
            raise Http404
        queryset = _own_history(request.user).order_by('-created_at', '-pk')
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(PaymentHistorySerializer(page, many=True).data)


class PaymentReceiptView(APIView):
    """9.14: confirmation of one's own completed payment; anything else is 404."""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PaymentReceiptSerializer)
    def get(self, request, order_id):
        if not payments_in_environment():  # open during a pause: the payer has to see the result
            raise Http404
        payment = get_object_or_404(_own_history(request.user), order_id=order_id, status=Payment.Status.COMPLETED)
        return Response(PaymentReceiptSerializer(payment).data)
