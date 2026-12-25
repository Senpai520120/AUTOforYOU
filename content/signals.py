from django.core.cache import cache
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .models import (
    ARTICLE_CACHE_KEY,
    BLOG_CACHE_KEY,
    CASES_CACHE_KEY,
    FAQ_CACHE_KEY,
    FAQ_PLACES,
    HOW_IT_WORKS_CACHE_KEY,
    PRICES_CACHE_KEY,
    Article,
    ArticleSlug,
    BlogPost,
    FaqItem,
    ImportCase,
    ImportStep,
    ServicePrice,
)


@receiver([post_save, post_delete], sender=ImportStep)
@receiver([post_save, post_delete], sender=FaqItem)
@receiver([post_save, post_delete], sender=Article)
@receiver([post_save, post_delete], sender=ServicePrice)
@receiver([post_save, post_delete], sender=ImportCase)
@receiver([post_save, post_delete], sender=BlogPost)
def invalidate_content_cache(sender, **kwargs):
    cache.delete_many([
        HOW_IT_WORKS_CACHE_KEY,
        PRICES_CACHE_KEY,
        CASES_CACHE_KEY,
        BLOG_CACHE_KEY,
        *(FAQ_CACHE_KEY.format(place=p) for p in FAQ_PLACES),
        *(ARTICLE_CACHE_KEY.format(slug=s) for s in ArticleSlug.values),
    ])
