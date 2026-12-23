from django.urls import path

from .views import ContactMessageCreateView

app_name = 'feedback'

urlpatterns = [
    path('', ContactMessageCreateView.as_view(), name='message-create'),
]
