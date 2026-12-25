from rest_framework import serializers

from .models import Article, BlogPost, FaqItem, ImportCase, ImportStep, ServicePrice


class ImportStepSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImportStep
        fields = ('title', 'description', 'duration')
        read_only_fields = fields


class FaqItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = FaqItem
        fields = ('question', 'answer')
        read_only_fields = fields


class ArticleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Article
        fields = ('title', 'body', 'updated_at')
        read_only_fields = fields


class ServicePriceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ServicePrice
        fields = ('service', 'price', 'currency', 'payment_stage', 'refund_condition')
        read_only_fields = fields


class ImportCaseSerializer(serializers.ModelSerializer):
    difference_usd = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = ImportCase
        fields = ('title', 'comment', 'planned_usd', 'actual_usd', 'difference_usd')
        read_only_fields = ('title', 'comment', 'planned_usd', 'actual_usd')


class BlogCardSerializer(serializers.ModelSerializer):
    class Meta:
        model = BlogPost
        fields = ('slug', 'title', 'summary', 'cover', 'published_at', 'updated_at')
        read_only_fields = fields


class BlogPostSerializer(BlogCardSerializer):
    class Meta(BlogCardSerializer.Meta):
        fields = (*BlogCardSerializer.Meta.fields, 'body')
        read_only_fields = fields
