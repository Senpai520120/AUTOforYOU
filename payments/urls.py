from django.urls import path

from .views import LiqPayCallbackView, LiqPayCheckoutView, PaymentConfigView, PaymentHistoryView, PaymentStatusView

# 'config/' and 'mine/' go before '<str:order_id>/' so the status route does not capture it.
urlpatterns = [
    path('liqpay/checkout/', LiqPayCheckoutView.as_view(), name='liqpay-checkout'),
    path('liqpay/callback/', LiqPayCallbackView.as_view(), name='liqpay-callback'),
    path('config/', PaymentConfigView.as_view(), name='payments-config'),
    path('mine/', PaymentHistoryView.as_view(), name='payments-mine'),
    path('<str:order_id>/', PaymentStatusView.as_view(), name='payments-status'),
]
