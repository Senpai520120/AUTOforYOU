"""Presentation of the Django admin: names and grouping of the menu. Access rules stay Django's own."""
from functools import update_wrapper

from django.contrib import admin
from django.contrib.auth.views import redirect_to_login
from django.urls import path, reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect

from . import admin_code, admin_code_views

# (slug, title, explanation, model labels in display order)
GROUPS = (
    ('requests', 'Заявки та звернення', 'Те, що люди надіслали й на що чекають відповіді.', (
        'leads.Lead', 'feedback.ContactMessage', 'reports.Report', 'users.DealerApplication',
    )),
    ('listings', 'Оголошення', 'Авто на сайті, модерація, автосалони та довідники для них.', (
        'local_listings.PendingLocalListingProxy', 'local_listings.LocalListing', 'listings.Listing',
        'vehicles.Vehicle', 'vehicles.VehicleMake', 'vehicles.VehicleModel', 'local_listings.DealerPage',
        'local_listings.DealerFeed', 'local_listings.ListingDailyStat', 'local_listings.ContactView',
        'local_listings.DealerContactView', 'local_listings.Region', 'local_listings.City',
        'local_listings.AuctionHost', 'local_listings.RejectionTemplate', 'local_listings.ModerationHintSettings',
        'local_listings.ModerationThresholds', 'local_listings.SoldWhereOption',
    )),
    ('masters', 'Майстри', 'Анкети майстрів, заявки до них та відгуки.', (
        'services.ProProfile', 'services.ServiceRequest', 'services.OpenRequest', 'services.Booking',
        'services.ProReview',
        'services.ServiceCategory', 'services.ProContactView',
    )),
    ('users', 'Користувачі та доступ', 'Акаунти, права, згоди та дії користувачів на сайті.', (
        'users.CustomUser', 'auth.Group', 'users.TrustedShop', 'users.ConsentRecord', 'messaging.Conversation',
        'messaging.Message', 'favorites.Favorite', 'saved_searches.SavedSearch',
    )),
    ('tariffs', 'Тарифи калькулятора', 'Ставки, доставка та курси, з яких рахується вартість авто.', (
        'pricing.CalculatorSettings', 'pricing.ExchangeRate', 'pricing.CustomsExciseRate', 'pricing.CustomsCalcRule',
        'pricing.PensionFundBracket', 'pricing.AuctionFeeTier', 'pricing.AuctionFixedFee', 'pricing.UsLandRoute',
        'pricing.UsStateRegion', 'pricing.OceanFreightRate', 'pricing.EuToUaDeliveryRate', 'pricing.UaDeliveryRate',
        'pricing.BrokerServiceFee', 'pricing.RepairCostRange', 'pricing.AnalogPriceEstimate', 'pricing.Calculation',
    )),
    ('content', 'Тексти сайту та SEO', 'Контакти, статті, відповіді на питання та сторінки для пошуковиків.', (
        'site_settings.SiteSettings', 'content.ImportStep', 'content.FaqItem', 'content.ServicePrice',
        'content.ImportCase', 'content.BlogPost', 'content.Article', 'landings.ModelLandingPage',
        'landings.LandingSelection', 'landings.AdLandingPage', 'landings.LandingSettings',
    )),
    ('money', 'Платежі та угоди', 'Оплати, угоди, комісія партнера, тарифи послуг і доставка.', (
        'payments.Payment', 'deals.Deal', 'deals.Review', 'leads.LeadCommission', 'leads.CommissionTerms',
        'leads.DealActual', 'local_listings.PromotionTariff', 'local_listings.DealerPlan',
        'local_listings.DealerSubscription', 'shipments.Shipment', 'shipments.TrackingEvent',
    )),
    ('channels', 'Telegram та сповіщення', 'Бот, канал, Instagram і повідомлення, які отримують люди.', (
        'telegram_bot.ChannelPost', 'telegram_bot.DailyDigest', 'telegram_bot.ChannelPublishingSettings',
        'telegram_bot.BotText', 'telegram_bot.TelegramLinkToken', 'instagram.InstagramPost',
        'instagram.InstagramSettings', 'leads.LeadNotificationSettings', 'notifications.NotificationTemplate',
        'notifications.Notification', 'notifications.DeliveryLog', 'notifications.MarketingSettings',
    )),
)
# Also takes every model that is not listed above, so a new model can never vanish from the menu.
FALLBACK_SLUG = 'technical'
FALLBACK_GROUP = (FALLBACK_SLUG, 'Технічне', 'Журнали, інтеграції та фонові завдання. Щодня не потрібне.')


def group_apps(apps: list[dict]) -> list[dict]:
    """Regroup Django's per-app list by meaning; the model entries (links, rights) are passed on untouched."""
    left = {
        model['model']._meta.label: {**model, 'app_label': app['app_label']}
        for app in apps for model in app['models']
    }
    groups = [
        _group(slug, title, description, [left.pop(label) for label in labels if label in left])
        for slug, title, description, labels in GROUPS
    ]
    rest = sorted(left.values(), key=lambda model: str(model['name']).lower())
    groups.append(_group(*FALLBACK_GROUP, rest))
    return [group for group in groups if group['models']]


def _group(slug: str, title: str, description: str, models: list[dict]) -> dict:
    return {
        'name': title, 'app_label': slug, 'app_url': '', 'has_module_perms': True, 'description': description,
        'collapsed': slug == FALLBACK_SLUG, 'models': models,
    }


class AutoforyouAdminSite(admin.AdminSite):
    site_header = site_title = 'AUTOforYOU: керування'
    index_title = 'Головна'
    site_url = None  # Django's own "view site" link is replaced by «На сайт» in admin/base_site.html

    def get_app_list(self, request, app_label=None):
        apps = super().get_app_list(request, app_label)
        # The page of one app keeps Django's list: its title and breadcrumbs name that app.
        return apps if app_label else group_apps(apps)

    def admin_view(self, view, cacheable=False):
        """Every admin page goes through here, custom ones too: the second sign-in step is enforced once."""
        def gated(request, *args, **kwargs):
            if admin_code.needs_code(request) and request.path != reverse('admin:logout', current_app=self.name):
                return redirect_to_login(request.get_full_path(), reverse('admin:code', current_app=self.name))
            return view(request, *args, **kwargs)
        return super().admin_view(update_wrapper(gated, view), cacheable)

    def each_context(self, request):
        context = super().each_context(request)
        if admin_code.needs_code(request):  # no menu and no account links before the code
            context.update(has_permission=False, available_apps=[], is_nav_sidebar_enabled=False)
        return context

    def get_urls(self):
        # Not through admin_view: this is the page that admin_view sends people to.
        code = path('code/', never_cache(csrf_protect(self.code_view)), name='code')
        return [code, *super().get_urls()]

    def code_view(self, request):
        return admin_code_views.code_page(self, request)
