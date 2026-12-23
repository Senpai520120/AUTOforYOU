"""9.14: limits of message photos, on top of the limit of replies."""
from rest_framework.throttling import UserRateThrottle


class MessagePhotoUploadThrottle(UserRateThrottle):
    """Counts only the messages that carry files: each one costs image processing and storage."""

    scope = 'message_photos'

    def allow_request(self, request, view):
        return super().allow_request(request, view) if request.FILES else True


class MessagePhotoDailyThrottle(MessagePhotoUploadThrottle):
    """The hourly limit alone would let one account fill the disk in a few days."""

    scope = 'message_photos_day'


class MessagePhotoViewThrottle(UserRateThrottle):
    """Own budget: a dialog full of photos must not use up the user's limit for the rest of the site."""

    scope = 'message_photo_views'
