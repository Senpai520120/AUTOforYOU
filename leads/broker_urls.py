from django.urls import path

from .views import (
    BrokerLeadActualView,
    BrokerLeadAssigneeView,
    BrokerLeadDetailView,
    BrokerLeadListView,
    BrokerLeadNoteView,
    BrokerLeadPartnerStatusView,
    BrokerLeadQualificationView,
    BrokerLeadReminderDoneView,
    BrokerLeadReminderView,
    BrokerLeadStatusView,
    BrokerLeadTakeView,
    BrokerStaffListView,
    LeadExportView,
)

app_name = 'broker'

urlpatterns = [
    path('staff/', BrokerStaffListView.as_view(), name='staff-list'),
    path('leads/', BrokerLeadListView.as_view(), name='lead-list'),
    path('leads/export.csv', LeadExportView.as_view(), name='lead-export'),
    path('leads/<int:pk>/', BrokerLeadDetailView.as_view(), name='lead-detail'),
    path('leads/<int:pk>/status/', BrokerLeadStatusView.as_view(), name='lead-status'),
    path('leads/<int:pk>/take/', BrokerLeadTakeView.as_view(), name='lead-take'),
    path('leads/<int:pk>/qualification/', BrokerLeadQualificationView.as_view(), name='lead-qualification'),
    path('leads/<int:pk>/partner-status/', BrokerLeadPartnerStatusView.as_view(), name='lead-partner-status'),
    path('leads/<int:pk>/notes/', BrokerLeadNoteView.as_view(), name='lead-notes'),
    path('leads/<int:pk>/reminder/', BrokerLeadReminderView.as_view(), name='lead-reminder'),
    path('leads/<int:pk>/reminder/done/', BrokerLeadReminderDoneView.as_view(), name='lead-reminder-done'),
    path('leads/<int:pk>/assignee/', BrokerLeadAssigneeView.as_view(), name='lead-assignee'),
    path('leads/<int:pk>/actual/', BrokerLeadActualView.as_view(), name='lead-actual'),
]
