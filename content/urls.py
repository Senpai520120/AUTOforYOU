from django.urls import path

from .views import (
    ArticleView,
    BlogListView,
    BlogPostView,
    CaseListView,
    FaqView,
    HowItWorksView,
    PriceListView,
)

urlpatterns = [
    path('how-it-works/', HowItWorksView.as_view(), name='content-how-it-works'),
    path('faq/', FaqView.as_view(), name='content-faq'),
    path('prices/', PriceListView.as_view(), name='content-prices'),
    path('cases/', CaseListView.as_view(), name='content-cases'),
    path('blog/', BlogListView.as_view(), name='content-blog'),
    path('blog/<slug:slug>/', BlogPostView.as_view(), name='content-blog-post'),
    path('articles/<slug:slug>/', ArticleView.as_view(), name='content-article'),
]
