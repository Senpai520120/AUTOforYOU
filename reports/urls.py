from django.urls import path

from .views import ReportCreateView, UserReportCreateView

urlpatterns = [
    path('', ReportCreateView.as_view(), name='report-create'),
    path('users/', UserReportCreateView.as_view(), name='report-user-create'),
]
