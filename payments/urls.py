from django.urls import path

from .views import LiqPayCallbackView, LiqPayCheckoutView, PaymentConfigView, PaymentStatusView

# 'config/' goes before '<str:order_id>/' so the status route does not capture it.
urlpatterns = [
    path('liqpay/checkout/', LiqPayCheckoutView.as_view(), name='liqpay-checkout'),
    path('liqpay/callback/', LiqPayCallbackView.as_view(), name='liqpay-callback'),
    path('config/', PaymentConfigView.as_view(), name='payments-config'),
    path('<str:order_id>/', PaymentStatusView.as_view(), name='payments-status'),
]
