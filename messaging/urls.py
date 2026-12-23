from django.urls import path

from .views import (
    ConversationBlockView,
    ConversationDetailView,
    ConversationListView,
    MessagePhotoView,
    StartConversationView,
    UnreadCountView,
)

urlpatterns = [
    path('start/', StartConversationView.as_view(), name='msg-start'),
    path('conversations/', ConversationListView.as_view(), name='msg-conversations'),
    path('conversations/<int:pk>/', ConversationDetailView.as_view(), name='msg-detail'),
    path('conversations/<int:pk>/block/', ConversationBlockView.as_view(), name='msg-block'),
    path('photos/<int:pk>/', MessagePhotoView.as_view(), name='msg-photo'),
    path('unread-count/', UnreadCountView.as_view(), name='msg-unread-count'),
]
