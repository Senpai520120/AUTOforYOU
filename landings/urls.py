from django.urls import path

from .views import (
    LandingDetailView,
    LandingListView,
    SelectionDetailView,
    SelectionListView,
)

urlpatterns = [
    path('', LandingListView.as_view(), name='landing-list'),
    path('selections/', SelectionListView.as_view(), name='landing-selection-list'),
    path('selections/<slug:slug>/', SelectionDetailView.as_view(), name='landing-selection-detail'),
    path('<slug:slug>/', LandingDetailView.as_view(), name='landing-detail'),
]
