from django.urls import path

from local_listings.views import CityListView, RegionListView

from . import feed_views, views

urlpatterns = [
    path('categories/', views.CategoryListView.as_view(), name='service-categories'),
    path('cities/', views.CatalogCityListView.as_view(), name='service-catalog-cities'),
    # The same reference lists as local listings, under a prefix that the C2C flag does not close.
    path('regions/', RegionListView.as_view(), name='service-regions'),
    path('regions/<int:region_id>/cities/', CityListView.as_view(), name='service-region-cities'),
    path('pros/', views.ProListView.as_view(), name='service-pros'),
    path('pros/<int:pk>/', views.ProDetailView.as_view(), name='service-pro'),
    path('pros/<int:pk>/contact/', views.ProContactView.as_view(), name='service-pro-contact'),
    path('pros/<int:pk>/reviews/', views.ProReviewListView.as_view(), name='service-pro-reviews'),
    path('pros/<int:pk>/save/', views.ProSaveView.as_view(), name='service-pro-save'),
    path('saved/', views.SavedMasterListView.as_view(), name='service-saved'),
    path('saved/status/', views.SaveStatusView.as_view(), name='service-saved-status'),
    path('saved/<int:pk>/', views.SavedMasterDetailView.as_view(), name='service-saved-item'),
    path('me/profile/', views.MyProfileView.as_view(), name='service-my-profile'),
    path('me/profile/submit/', views.MyProfileSubmitView.as_view(), name='service-my-profile-submit'),
    path('me/profile/photos/', views.MyPhotoListView.as_view(), name='service-my-photos'),
    path('me/profile/photos/<int:pk>/', views.MyPhotoDetailView.as_view(), name='service-my-photo'),
    path('requests/', views.RequestListCreateView.as_view(), name='service-requests'),
    path('requests/incoming/', views.IncomingRequestListView.as_view(), name='service-requests-incoming'),
    path('requests/<int:pk>/status/', views.RequestStatusView.as_view(), name='service-request-status'),
    path('requests/<int:pk>/cancel/', views.RequestCancelView.as_view(), name='service-request-cancel'),
    path('requests/<int:pk>/review/', views.RequestReviewView.as_view(), name='service-request-review'),
    path('requests/<int:pk>/outcome/', views.RequestOutcomeView.as_view(), name='service-request-outcome'),
    path('open-requests/', feed_views.OpenRequestListCreateView.as_view(), name='service-open-requests'),
    path('open-requests/<int:pk>/', feed_views.OpenRequestDetailView.as_view(), name='service-open-request'),
    path('open-requests/<int:pk>/extend/', feed_views.OpenRequestExtendView.as_view(),
         name='service-open-request-extend'),
    path('open-requests/<int:pk>/close/', feed_views.OpenRequestCloseView.as_view(),
         name='service-open-request-close'),
    path('open-requests/<int:pk>/offers/', feed_views.OpenRequestOfferListView.as_view(),
         name='service-open-request-offers'),
    path('open-requests/<int:pk>/offers/<int:offer_pk>/choose/', feed_views.ChooseOfferView.as_view(),
         name='service-offer-choose'),
    path('feed/', feed_views.FeedView.as_view(), name='service-feed'),
    path('feed/settings/', feed_views.FeedSettingsView.as_view(), name='service-feed-settings'),
    path('feed/<int:pk>/offers/', feed_views.OfferCreateView.as_view(), name='service-offer-create'),
    path('offers/', feed_views.MyOfferListView.as_view(), name='service-my-offers'),
    path('offers/<int:pk>/withdraw/', feed_views.OfferWithdrawView.as_view(), name='service-offer-withdraw'),
    path('reviews/<int:pk>/reply/', views.ReviewReplyView.as_view(), name='service-review-reply'),
    path('reviews/<int:pk>/report/', views.ReviewReportView.as_view(), name='service-review-report'),
]
