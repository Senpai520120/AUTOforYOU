from django.urls import path

from instagram.views import InstagramPhotoView

urlpatterns = [
    path('photo/<str:token>.jpg', InstagramPhotoView.as_view(), name='instagram-photo'),
]
