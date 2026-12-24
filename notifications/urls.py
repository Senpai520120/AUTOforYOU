from django.urls import path

from .settings_views import NotificationSettingsView
from .unsubscribe_views import UnsubscribeView
from .views import MarkReadView, NotificationListView, UnreadCountView

urlpatterns = [
    path('', NotificationListView.as_view(), name='notifications-list'),
    path('settings/', NotificationSettingsView.as_view(), name='notifications-settings'),
    path('mark-read/', MarkReadView.as_view(), name='notifications-mark-read'),
    path('unread-count/', UnreadCountView.as_view(), name='notifications-unread-count'),
    path('unsubscribe/<str:token>/', UnsubscribeView.as_view(), name='unsubscribe'),
]
