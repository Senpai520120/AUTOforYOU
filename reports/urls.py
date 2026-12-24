from django.urls import path

from .mine import MyReportListView
from .views import ReportCreateView, UserReportCreateView

urlpatterns = [
    path('', ReportCreateView.as_view(), name='report-create'),
    path('mine/', MyReportListView.as_view(), name='report-mine'),
    path('users/', UserReportCreateView.as_view(), name='report-user-create'),
]
