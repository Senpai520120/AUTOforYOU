from django.urls import path

from .views import EmailOptionsView, LeadCreateView, MyLeadsView, SendCalculationView

app_name = 'leads'

urlpatterns = [
    path('', LeadCreateView.as_view(), name='lead-create'),
    path('mine/', MyLeadsView.as_view(), name='lead-mine'),
    path('email-options/', EmailOptionsView.as_view(), name='email-options'),
    path('send-calculation/', SendCalculationView.as_view(), name='send-calculation'),
]
