from django.urls import path

from .views import (
    ActiveRatesView,
    CalculateView,
    CalculationShareView,
    PriceTableView,
    SharedCalculationView,
)

urlpatterns = [
    path('calculate/', CalculateView.as_view(), name='pricing-calculate'),
    path('rates/', ActiveRatesView.as_view(), name='pricing-rates'),
    path('price-table/', PriceTableView.as_view(), name='pricing-price-table'),
    path('calculations/<int:pk>/share/', CalculationShareView.as_view(), name='pricing-calculation-share'),
    path('shared/', SharedCalculationView.as_view(), name='pricing-shared-calculation'),
]
