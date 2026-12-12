from django.urls import path

from .views import SavedSearchConfigView, SavedSearchDetailView, SavedSearchListView

urlpatterns = [
    path('', SavedSearchListView.as_view(), name='saved-searches-list'),
    path('config/', SavedSearchConfigView.as_view(), name='saved-searches-config'),
    path('<int:pk>/', SavedSearchDetailView.as_view(), name='saved-searches-detail'),
]
