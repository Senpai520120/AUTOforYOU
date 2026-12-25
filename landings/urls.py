from django.urls import path

from .views import (
    AdLandingDetailView,
    LandingDetailView,
    LandingListView,
    SelectionDetailView,
    SelectionListView,
)

urlpatterns = [
    path('', LandingListView.as_view(), name='landing-list'),
    path('ad/<slug:slug>/', AdLandingDetailView.as_view(), name='landing-ad-detail'),
    path('selections/', SelectionListView.as_view(), name='landing-selection-list'),
    path('selections/<slug:slug>/', SelectionDetailView.as_view(), name='landing-selection-detail'),
    path('<slug:slug>/', LandingDetailView.as_view(), name='landing-detail'),
]
