from django.urls import path

from .views import AgentVisitView, MetricEventView

urlpatterns = [
    path('event/', MetricEventView.as_view(), name='metrics-event'),
    path('agent/', AgentVisitView.as_view(), name='metrics-agent'),
]
