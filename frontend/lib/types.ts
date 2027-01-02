import type { ImportOrigin } from './labels';
export type AccountType = 'private' | 'master' | 'dealer' | 'importer';
export type ImportRegion = 'usa' | 'europe' | 'asia';

export interface User {
  id: number;
  /** null — made through Telegram and no email added yet (9.94). */
  email: string | null;
  first_name: string;
  last_name: string;
  phone: string;
  // role is a label, not a privilege. A new registration is always 'buyer'; broker, moderator
  // and admin are assigned only by the admin. Rights are checked by is_admin_role and is_verified_dealer
  // (is_staff is only for admin access).
  role: 'buyer' | 'dealer' | 'broker' | 'moderator' | 'admin';
  is_verified_dealer: boolean;
  /** Who the user calls themselves; private profile data, grants no rights. */
  account_types?: AccountType[];
  import_regions?: ImportRegion[];
  has_master_profile?: boolean;
  /** Profile photo: the small copy and the full one; null — none. */
  avatar_url?: string | null;
  avatar_full_url?: string | null;
  is_email_verified: boolean;
  is_staff: boolean;
  is_admin_role: boolean;
  created_at: string;
  telegram_id: number | null;
  /** false — the account was made through Google or Telegram and has no password yet. */
  has_password?: boolean;
  /** 9.94: no password, Telegram connected and switched on — actions are confirmed in Telegram. */
  telegram_confirmation?: boolean;
  /** 4.10: the phone is confirmed by one's own contact in Telegram (without it, posting listings is closed). */
  phone_verified?: boolean;
  verified_phone?: string | null;
  // Cancellation period (1.8): the date of final deletion, or null.
  deletion_scheduled_for: string | null;
}

export interface VehicleImage {
  id: number;
  image: string | null;   // null when photo lives only in source_url
  source_url: string;     // original URL from auction lot import
  is_primary: boolean;
}

export interface Vehicle {
  id: number;
  vin: string;
  make: string;
  model: string;
  year: number;
  engine_cc: number;
  fuel_type: 'petrol' | 'diesel' | 'electric' | 'hybrid';
  mileage_km: number;
  damage_type: string;
  source_auction: 'copart' | 'iaai' | 'other';
  lot_number: string;
  images: VehicleImage[];
  created_at: string;
}

export interface Listing {
  id: number;
  vehicle: number;
  vehicle_detail: Vehicle;
  price: string;
  currency: 'USD' | 'UAH' | 'EUR';
  channel: 'retail' | 'wholesale';
  status: 'in_transit' | 'in_stock' | 'sold';
  repair_description: string;
  calculation: number | null;
  is_express_buyout: boolean;
  express_buyout_until: string | null;
  is_express_active: boolean;
  /** 11.3: what the source says about the lot; only `active` is listed in the catalogue. */
  availability: 'active' | 'removed' | 'sold';
  is_demo: boolean;
  source_title: string;
  source_disclaimer: string;
  last_seen_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

/** Local catalog page: adds the date of the exchange rate used by the price filter (4.4). */
export interface LocalCatalogResponse<T> extends PaginatedResponse<T> {
  price_currency_rates_date: string | null;
  /** Nothing matched the text query exactly: the results only look alike. */
  search_similar?: boolean;
}

export interface CalcBreakdown {
  auction_price_usd: string;
  auction_fee_usd: string;
  // 9.51: a separate auction fee for the title processing; old calculations do not have this field
  auction_fee_title_handling_usd?: string;
  us_land_usd: string;
  ocean_freight_usd: string;
  eu_to_ua_usd: string;
  customs_value_usd: string;
  excise_eur: string;
  excise_uah: string;
  duty_usd: string;
  duty_uah: string;
  vat_base_uah: string;
  vat_uah: string;
  pension_fund_uah: string;
  customs_total_uah: string;
  total_usd: string;
  total_uah: string;
  // 10.1: the full sum with excise, VAT and the pension fee; old calculations do not have it
  total_usd_full?: string;
  is_estimate: boolean;
  // 2.7: after customs clearance; null / pending — «уточнюється менеджером»
  ua_delivery_usd: string | null;
  ua_delivery_pending: boolean;
  broker_services: { title: string; amount_usd: string }[];
  broker_services_total_usd: string;
  broker_services_pending: boolean;
  // 9.60: informational range outside every total; calculations saved earlier have no field
  repair?: RepairRange | null;
}

export interface RepairRange {
  source: 'admin' | 'user';
  /** Empty for the visitor's own figures. */
  damage_type: string;
  min_usd: string;
  max_usd: string;
  currency: 'USD';
}

export interface CalcResult {
  calculation_id: number;
  /**
   * Confirms that the calculation was received by exactly this visitor; it is returned together with the
   * request.
   */
  calculation_token: string;
  is_estimate: boolean;
  // Q5: the customs clearance rule is checked with the broker; while false — «Орієнтовний розрахунок».
  rules_confirmed: boolean;
  rates_validity_date: string;
  rates_updated_on: string | null;
  // 9.51: when the auction fees were checked against the auction site (null — no date); stale — over 90 days
  fees_checked_on?: string | null;
  fees_stale?: boolean;
  exclusions?: string[];
  exchange_rate_date: string;
  usd_to_uah: string;
  warning: string;
  // 2.6: demo — there is an unverified applied rate or a rate from the seed; only then the demo banner is
  // shown.
  is_demo: boolean;
  estimate_note: string;
  demo_banner: DemoBannerTexts;
  // Rates as a Decimal string ("0.1000"), for the labels «Мито 10%».
  applied_rates: AppliedRates & {
    excise_eur_per_100cc?: string;
    ev_excise_eur_per_kwh?: string;
  };
  breakdown: CalcBreakdown;
}

export interface AppliedRates {
  duty_rate: string;
  vat_rate: string;
  pension_fund_rate: string;
}

/** The part of a breakdown a shared link shows. */
export type SharedBreakdown = Omit<CalcBreakdown,
  'auction_fee_title_handling_usd' | 'customs_value_usd' | 'vat_base_uah' | 'is_estimate' | 'broker_services_total_usd'>;

// POST /api/v1/pricing/shared/: the frozen snapshot, nothing is recalculated.
export interface SharedCalculation {
  created_at: string;
  is_estimate: boolean;
  is_demo: boolean;
  rates_date: string | null;
  rates_updated_on: string | null;
  exchange_rate_date: string | null;
  usd_to_uah: string | null;
  applied_rates: AppliedRates;
  vehicle: {
    vehicle_year: number;
    fuel_type: string;
    engine_cc: number;
    hybrid_engine: string | null;
    battery_capacity_kwh: string | null;
    auction: string;
  };
  breakdown: SharedBreakdown;
  /** What is not included, as the calculator shows it. */
  exclusions?: string[];
  warning: string;
  estimate_note: string;
  demo_banner: DemoBannerTexts;
}

export interface DemoBannerTexts {
  title: string;
  text: string;
}

export interface CalcOption {
  value: string;
  label: string;
}

export type FuelOption = CalcOption & { requires_battery: boolean };

// GET /api/v1/pricing/rates/ (2.6, Q11): the form reference data from active rates, without sums.
export interface CalcOptions {
  auctions: CalcOption[];
  auction_locations: (CalcOption & { us_ports: string[] })[];
  /** Present once the owner mapped states to regions; `region: null` - no tariff for the state. */
  us_states?: (CalcOption & { region: string | null })[];
  us_ports: (CalcOption & { eu_ports: string[] })[];
  eu_ports: CalcOption[];
  fuel_types: FuelOption[];
  member_types: CalcOption[];
  payment_types: CalcOption[];
  title_types: CalcOption[];
  /** The only sets that have an auction fee; the four lists are not a free choice of each (an old backend does not send it). */
  combinations?: { auction: string; member_type: string; payment_type: string; title_type: string }[];
  defaults: {
    member_type: string | null; payment_type: string | null; title_type: string | null;
    /** The general estimate route (an old backend does not send it). */
    auction_location?: string | null; us_port?: string | null; eu_port?: string | null;
  };
  is_configured: boolean;
}

// 2.7 (Q11): for guests — without sums; the sums come in the calculation.
export interface UaDeliveryOption {
  id: number;
  destination: string;
  eu_port: string | null;
  quote_on_request: boolean;
}

export interface CalcRatesResponse {
  options: CalcOptions;
  ua_delivery_rates: UaDeliveryOption[];
  broker_service_fees: { id: number; title: string }[];
  // 9.60: damage types that have a repair range; empty - only the visitor's own estimate is offered
  repair_cost_ranges?: { id: number; damage_type: string }[];
  is_demo: boolean;
  demo_banner: DemoBannerTexts;
}

export interface TrackingEvent {
  id: number;
  status: string;
  status_display: string;
  note: string;
  photo: string | null;
  created_at: string;
}

export interface Shipment {
  id: number;
  container_no: string;
  vessel: string;
  arrival_port_eu: string;
  arrival_port_eu_display: string;
  eta: string | null;
  status: string;
  status_display: string;
  vehicle_count: number;
  events?: TrackingEvent[];
  created_at: string;
}

export interface Calculation {
  id: number;
  inputs_snapshot: Record<string, unknown>;
  breakdown: CalcBreakdown;
  total_usd: string;
  total_uah: string;
  is_estimate: boolean;
  created_at: string;
  /** Set while the calculation is shared by link. */
  share_token: string | null;
}

export interface TrustedShop {
  id: number;
  name: string;
  type: 'service' | 'painter' | 'parts' | 'other';
  contacts: string;
  rating: number;
  notes: string;
  created_at: string;
  updated_at: string;
}

export interface DealerApplication {
  id: number;
  company_name: string;
  full_name: string;
  contact_phone: string;
  documents: string;
  status: 'pending' | 'approved' | 'rejected';
  review_notes: string;
  created_at: string;
  reviewed_at: string | null;
}

// ─── C2C: local listings ─────────────────────────────────────────────────

export interface Region {
  id: number;
  name: string;
  slug: string;
}

export interface City {
  id: number;
  name: string;
  slug: string;
  region: number;
  region_name: string;
  district_name?: string;
}

/** 8.2: a hint for the locality search (GET /local/cities/). */
export interface CityOption {
  id: number;
  name: string;
  region: number;
  region_name: string;
  district_name: string;
  label: string;
}

export type LocalFuelType = 'petrol' | 'diesel' | 'electric' | 'hybrid' | 'gas';
export type LocalTransmission = 'auto' | 'manual' | 'cvt' | 'robot';
export type LocalBodyType = 'sedan' | 'suv' | 'hatchback' | 'wagon' | 'coupe' | 'minivan' | 'pickup' | 'convertible' | 'other';
export type LocalCondition = 'new' | 'used' | 'damaged';
export type LocalStatus = 'draft' | 'active' | 'pending' | 'rejected' | 'expired' | 'sold' | 'hidden' | 'blocked' | 'deleted';
export type LocalCurrency = 'UAH' | 'USD' | 'EUR';
export type LocalPriceType = 'fixed' | 'negotiable';
export type LocalSellerType = 'private' | 'dealer';

export interface LocalListingImage {
  id: number;
  image: string | null;
  /** 8.4: a thumbnail for cards (null — no photo until 8.4). */
  thumbnail?: string | null;
  source_url: string;
  is_primary: boolean;
}

/** The limits of the listing form from the server: GET /api/v1/local/config/ (task 4.2). */
export interface LocalConfig {
  max_photos: number;
  photo_max_size_mb: number;
  allowed_types: string[];
  max_active_listings: number;
  posting_open: boolean;
  /** 8.3: largest accepted mileage, km. */
  mileage_max?: number;
  /** 10.35: the lawyer's text about the tax on a sale; '' — nothing to show. */
  sale_notice?: string;
  /** 8.5: the maximum length of the description. */
  description_max?: number;
  /** 8.4: the minimum number of photos for approval (0 — no minimum). */
  min_photos?: number;
  /** 8.2: the limits of the locality search (an old backend may not return them). */
  city_search_min_chars?: number;
  city_search_limit?: number;
}

/** 8.1: make or model of the catalogue; `aliases` are stored lower-case without spaces. */
export interface CatalogItem {
  id: number;
  name: string;
  aliases: string[];
  /** Models only: bodies the open MVS register knows; empty - no data. */
  usual_bodies?: string[];
}

export interface LocalListing {
  id: number;
  make: string;
  model: string;
  /** null — an old listing whose text is not in the catalogue. */
  make_id?: number | null;
  /** Only on the ad itself, for the link to the page of the make (9.9). */
  make_slug?: string | null;
  model_id?: number | null;
  year: number;
  mileage_km: number;
  engine_cc: number | null;
  fuel_type: LocalFuelType;
  transmission: LocalTransmission;
  body_type: LocalBodyType;
  condition: LocalCondition;
  /** 8.3: '' / null — not stated (listings created before these fields). */
  drive_type?: string;
  color?: string;
  customs_cleared?: boolean | null;
  accident?: boolean | null;
  /** 4.11: the VIN is masked for everyone but the owner and moderators unless the site shows it in full. */
  import_origin?: ImportOrigin | '';
  doors?: number | null;
  /** Only in drafts saved in the browser before 9.65. */
  imported_from_usa?: boolean;
  vin?: string;
  auction_history_url?: string;
  /** 9.1: VIN and plate come empty to everyone else unless the seller asked to show them; the show_* marks reach only
   * the owner and moderators. */
  show_vin?: boolean;
  plate_number?: string;
  show_plate?: boolean;
  engine_power_hp?: number | null;
  was_taxi?: boolean | null;
  owners_count?: number | null;
  exchange?: boolean | null;
  exchange_note?: string;
  /** 8.3: day of approval, else of creation. */
  published_at?: string;
  price: string;
  currency: LocalCurrency;
  /** 10.24: the sum in USD at the rate at the time of saving; null — there was no rate. */
  price_usd?: string | null;
  price_type: LocalPriceType;
  /** 9.7: a recent cut below every earlier price of the ad. */
  price_reduced?: boolean;
  /** Only in a radius search: from the chosen city to the city of the ad (9.8). */
  distance_km?: number | null;
  distance_from?: string | null;
  /** 9.7: ad page only, newest first. */
  price_history?: { price: string; currency: LocalCurrency; changed_at: string }[];
  region: number;
  region_name: string;
  city: number;
  city_name: string;
  description: string;
  status: LocalStatus;
  seller_type: LocalSellerType;
  owner_name: string;
  /** true only for the owner (present in the listing details). */
  is_owner?: boolean;
  contact_phone: string | null;
  rejection_reason: string | null;
  /** 4.3: the reason for the block — only for the owner and the moderator. */
  blocked_reason?: string | null;
  /** 4.3: the sale date and the noindex flag for the «Продано» page (after LOCAL_LISTING_SOLD_NOINDEX_DAYS). */
  sold_at?: string | null;
  sold_channel?: '' | 'on_site' | 'off_site';
  sold_noindex?: boolean;
  /** 4.3: only in the owner's cabinet — whether to show «Продовжити» / «Відновити». */
  can_renew?: boolean;
  images: LocalListingImage[];
  /** 8.4: only in the owner's cabinet. */
  photos_count?: number;
  expires_at: string | null;
  expiry_warned: boolean;
  promoted_until: string | null;
  bumped_at: string | null;
  seller_has_badge: boolean;
  /** 9.19: «Партнер AUTOforYOU», a mark of cooperation. */
  seller_is_partner: boolean;
  /** 9.57: the Telegram channel from which staff entered the listing (without @); empty — none. */
  source_channel?: string;
  seller_avg_rating?: number | null;
  seller_deal_count?: number;
  /** 8.6: only in the listing details — the seller block. */
  seller_id?: number;
  seller_avatar_url?: string | null;
  /** 8.6: «YYYY-MM» — the seller's registration month. */
  seller_member_since?: string | null;
  seller_active_listings_count?: number;
  /** The public page of the dealer who owns the ad (9.21); null when there is none. */
  dealer_page_slug?: string | null;
  created_at: string;
  updated_at: string;
}

/** 4.3: a variant of the «Де продали?» survey (edited in the admin). */
export interface SoldWhereOption {
  id: number;
  code: string;
  title: string;
}

export interface PromotionTariff {
  id: number;
  code: string;
  name: string;
  type: 'renew' | 'bump' | 'top';
  price: string;
  currency: string;
  duration_days: number;
  description: string;
  /** 4.1: the price is not yet confirmed by the owner (indicative). */
  is_demo?: boolean;
}

/** GET /api/v1/payments/config/ (without secrets). */
export interface PaymentsConfig {
  enabled: boolean;
  configured: boolean;
  sandbox: boolean;
}

/** GET /api/v1/payments/<order_id>/ (only the payment's author). */
export interface PaymentStatus {
  status: string;
  purpose: string;
  amount: string;
  currency: string;
  tariff: string | null;
  local_listing_id: number | null;
  applied: boolean;
}

export interface PromoteCheckout {
  payment_id: number;
  order_id: string;
  tariff: string;
  amount: string;
  currency: string;
  checkout_url: string;
  form_data: Record<string, string>;
  sandbox: boolean;
}

export interface LocalListingFilters {
  /** One id or several separated by commas (9.8). */
  make_id?: string;
  model_id?: string;
  make?: string;
  model?: string;
  year_min?: string;
  year_max?: string;
  price_min?: string;
  price_max?: string;
  price_currency?: string;
  fuel_type?: string;
  transmission?: string;
  body_type?: string;
  region?: string;
  city?: string;
  radius_km?: string;
  mileage_max?: string;
  drive_type?: string;
  color?: string;
  customs_cleared?: string;
  accident?: string;
  import_origin?: string;
  /** Saved searches and links made before 9.65. */
  imported_from_usa?: string;
  doors?: string;
  was_taxi?: string;
  exchange?: string;
  engine_power_min?: string;
  engine_power_max?: string;
  engine_cc_min?: string;
  engine_cc_max?: string;
  with_photos?: string;
  seller_type?: string;
  search?: string;
  ordering?: string;
  page?: number;
}

// ─── Messaging ───────────────────────────────────────────────────────────────

/** 9.71: `direct` — correspondence without a listing, from the public page of a master or a seller. */
export type ConversationKind = 'ad' | 'direct';

export interface MessageParticipant {
  /** Only in dialogs about a listing: personal ones do not return the account id (9.71). */
  id?: number;
  /** is_me and role — only in personal dialogs; role is empty for a deleted account. */
  is_me?: boolean;
  display_name: string;
  role?: 'master' | 'seller' | 'dealer' | 'user' | '';
  /** null — no photo, or the participant is shown as a master. */
  avatar_url?: string | null;
}

/** 9.14: a private photo of a message; the URLs are paths of the API and need the session. */
export interface ChatPhoto {
  id: number;
  url: string;
  thumbnail_url: string;
}

export interface PhotoLimits {
  max_count: number;
  max_size_mb: number;
  max_total_mb: number;
  allowed_types: string[];
}

export interface ChatMessage {
  id: number;
  /** In dialogs about a listing; in personal ones is_me is used instead. */
  sender?: number;
  is_me?: boolean;
  sender_name: string;
  /** Empty for a message of photos only. */
  text: string;
  images: ChatPhoto[];
  created_at: string;
  read_at: string | null;
  /** 9.6: signs of fraud in another person's message; the text stays as sent. */
  warnings?: MessageWarningKind[];
}

export type MessageWarningKind = 'prepayment' | 'card_request' | 'card' | 'messenger' | 'link';

export interface ConversationSummary {
  id: number;
  kind: ConversationKind;
  subject_title: string;
  subject_url: string;
  other_participant: MessageParticipant | null;
  last_message_text: string;
  last_message_at: string;
  unread_count: number;
}

export interface ConversationBlockState {
  can_block: boolean;
  blocked_by_me: boolean;
}

export interface ConversationDetail {
  id: number;
  kind: ConversationKind;
  /** How many messages can still be sent before the first reply; null — no limit. */
  messages_left: number | null;
  subject_title: string;
  subject_url: string;
  participants: MessageParticipant[];
  messages: ChatMessage[];
  /** 9.14: the reader's own block only; the other side's block is not disclosed. */
  block: ConversationBlockState;
  photo_limits: PhotoLimits;
  /** There are earlier messages: load more via ?before=<id of the first> (4.7). */
  has_earlier: boolean;
  created_at: string;
  last_message_at: string;
}

export interface StartConversationResult {
  conversation_id: number;
  created: boolean;
}

// ─── Notifications ───────────────────────────────────────────────────────────

export type NotificationType =
  | 'new_message'
  | 'lead_status'
  | 'listing_approved'
  | 'listing_rejected'
  | 'listing_expiring'
  | 'saved_search_match'
  | 'deal_proposed'
  | 'deal_confirmed'
  | 'deal_cancelled'
  | 'review_received'
  | 'service_request_new'
  | 'service_request_status'
  | 'service_review_ask'
  | 'service_review_new'
  | 'service_profile_status'
  | 'service_moderation'
  | 'open_request_new'
  | 'open_request_offer'
  | 'open_request_closing'
  | 'open_request_no_offers'
  | 'open_request_chosen'
  | 'open_request_hidden'
  | 'open_request_ended';

export interface AppNotification {
  id: number;
  type: NotificationType;
  title: string;
  text: string;
  link: string;
  is_read: boolean;
  created_at: string;
}

// ─── Favorites ───────────────────────────────────────────────────────────────

/** Available favorite: shows the listing card data. */
export interface FavoriteAvailable {
  id: number;
  listing_type: 'local' | 'imported';
  listing_id: number;
  unavailable: false;
  /** 11.8: an imported lot its source no longer offers keeps the card with a mark. */
  availability: 'active' | 'removed' | 'sold';
  title: string;
  url: string;
  price: string | null;
  currency: string | null;
  image_url: string | null;
  created_at: string;
  /** 9.14: cheaper than the public price it had when added; private ads only. */
  price_drop: { old_price: string; new_price: string; difference: string; currency: string } | null;
}

/** Listing is no longer public (4.4, 05-S7): no title/price/photo, only a stub text. */
export interface FavoriteUnavailable {
  id: number;
  listing_type: 'local' | 'imported';
  listing_id: number;
  unavailable: true;
  unavailable_text: string;
  created_at: string;
}

export type FavoriteItem = FavoriteAvailable | FavoriteUnavailable;

// ─── Saved searches ──────────────────────────────────────────────────────────

/** `local`: private ads (/ua); `lot`: import lots (/listings), 11.10. */
export type SavedSearchKind = 'local' | 'lot';

export type SavedSearchFrequency = 'instant' | 'daily';

export interface SavedSearch {
  id: number;
  kind: SavedSearchKind;
  name: string;
  filters: Record<string, string>;
  /** Name of the city in the filters, «» without one. */
  city_name?: string;
  /** false — the search is paused. */
  notify: boolean;
  /** Emails about new matches. */
  email: boolean;
  frequency: SavedSearchFrequency;
  last_notified_at: string | null;
  created_at: string;
}

export type NotificationGroup = 'messages' | 'my_ads' | 'requests' | 'saved_searches' | 'favorites';
export type NotificationChannel = 'site' | 'telegram' | 'email';

/** GET/PATCH /api/v1/notifications/settings/. A group lists only the channels it has. */
export interface NotificationSettings {
  groups: Record<NotificationGroup, Partial<Record<NotificationChannel, boolean>>>;
  quiet_hours: { enabled: boolean; start: string; end: string };
  telegram_linked: boolean;
}

/** GET /api/v1/saved-searches/config/ — frequency text and per-user limit come from the backend. */
export interface SavedSearchConfig {
  schedule_text: string;
  /** How often lots are matched and the daily message limit (11.10). */
  lot_schedule_text: string;
  max_per_user: number;
}

export interface VinPrefillResult {
  make: string | null;
  model: string | null;
  make_id: number | null;
  model_id: number | null;
  year: number | null;
  engine_cc: number | null;
  fuel_type: string | null;
  body_class: string | null;
  cached: boolean;
  error?: string;
}

// ─── Reports ─────────────────────────────────────────────────────────────────

export type ReportReason = 'spam' | 'wrong_info' | 'inappropriate' | 'fraud' | 'duplicate' | 'insult' | 'other'
  | 'wanted_or_pledge' | 'profile_photo';

export interface MyReport {
  id: number;
  reason: ReportReason;
  reason_label: string;
  created_at: string;
  state: 'new' | 'helped' | 'no_violation' | 'checked';
  target: { kind: 'listing' | 'user' | 'review' | 'request'; available: boolean; title: string; url: string };
}

export interface ReportPayload {
  listing: number;
  reason: ReportReason;
  comment?: string;
}

/** A complaint about a person: from their seller page (`user`) or from a dialogue with them (`conversation`). */
export type UserReportPayload = ({ user: number } | { conversation: number }) & {
  reason: ReportReason;
  comment?: string;
};

// ─── Deals & Reviews ─────────────────────────────────────────────────────────

export type DealStatus = 'proposed' | 'confirmed' | 'cancelled';

export interface DealUser {
  id: number;
  display_name: string;
}

export interface DealListing {
  id: number;
  make: string;
  model: string;
  year: number;
}

export interface DealReview {
  id: number;
  rating: number;
  text: string;
  author_name: string;
  created_at: string;
}

export interface Deal {
  id: number;
  listing: DealListing;
  seller: DealUser;
  buyer: DealUser;
  status: DealStatus;
  created_at: string;
  confirmed_at: string | null;
  review: DealReview | null;
}

export interface ReviewPayload {
  rating: number;
  text?: string;
}

export type OwnerLegalForm = 'fop' | 'tov' | 'other' | '';

/** Public site settings (GET /api/v1/site-settings/). */
export interface SiteSettings {
  owner_legal_form: OwnerLegalForm;
  owner_legal_name: string;
  owner_code: string;
  owner_address: string;
  support_email: string;
  privacy_email: string;
  phone: string;
  manager_contact: string;
  telegram_channel_url: string;
  /** 13.22: absent while the admin field is empty. */
  viber_url?: string;
  /** 9.31: the line above every page; empty = no banner (also after its last day). */
  announcement_text?: string;
  announcement_url?: string;
  partner_name: string;
  partner_legal_name: string;
  /** 13.27: lawyer's wording next to the home form; empty = hidden. */
  partner_service_note: string;
  /** Trust (task 10.8): empty = do not show. */
  about_text: string;
  lead_response_hours: number | null;
  lead_next_steps: string;
  /** Tips «Як перевірити авто» (task 10.29): one per line; empty = the block is hidden. */
  listing_check_tips: string;
  listing_moderation_hours: number | null;
  /** 13.18: threshold of the home page feed; null = no feed. */
  home_listings_min: number | null;
  /** The ready text of the partner consent (the single source is the backend; empty if there is no partner). */
  partner_consent_text: string;
  data_retention_years: number | null;
  log_retention_days: number;
  account_deletion_grace_days: number;
  legal_docs_approved: boolean;
  legal_docs_updated_at: string | null;
  legal_docs_version: string;
  legal_docs_reconsent_required: boolean;
  owner_configured: boolean;
  /** Module flags (task 2.8): the source of truth is the backend .env, read-only. */
  lots_enabled: boolean;
  b2b_enabled: boolean;
  dealers_enabled: boolean;
  shipments_enabled: boolean;
  vin_reports_enabled: boolean;
  services_enabled: boolean;
  service_feed_enabled: boolean;
  service_feed_photos_enabled: boolean;
  service_works_enabled: boolean;
  service_booking_enabled: boolean;
  direct_messages_enabled: boolean;
  buy_vs_import_enabled: boolean;
  mvs_registry_enabled: boolean;
  /** 9.22: the dealer's listings are updated from a CSV file at their address. */
  dealer_feed_enabled: boolean;
  /** 9.46: the form is filled from one's own post or the dealer's page. */
  link_import_enabled: boolean;
  /** The «Оголошення по Україні» section and payments (task 6.7): the source of truth is the backend .env. */
  c2c_enabled: boolean;
  /** false = «seed»: listings are entered by staff; posting, messages and deals are closed. */
  c2c_public_posting_enabled: boolean;
  payments_enabled: boolean;
  /** The partner link carVertical (3.2a); an empty string — there is no link. */
  carvertical_partner_url: string;
  /**
   * The public IDs of analytics (3.5): only non-empty ones. GA4 and PostHog — after consent; Cloudflare WA — without a
   * cookie.
   */
  analytics?: { ga4_id?: string; cloudflare_token?: string; posthog_key?: string };
  /** Public configuration (task 6.4): the listing limits and the bot name from the backend .env. */
  local_listing_max_active: number;
  local_listing_expiry_days: number;
  local_listing_max_photos: number;
  local_listing_photo_max_size_mb: number;
  /** The bot name without @; an empty string — the bot is not configured. */
  telegram_bot_username: string;
  /** 8.6: the text of the banner «не вносьте передоплату»; an empty string — the banner is hidden. */
  prepayment_warning_text?: string;
  /** 9.6: advice under a revealed phone; empty = not shown. */
  phone_safety_note?: string;
}

/** 8.6: the public seller page (GET /api/v1/local/sellers/<id>/). */
export interface SellerReview {
  rating: number;
  /** Empty if the review contains contacts (the server does not show unverified text). */
  text: string;
  created_at: string;
  author_name: string;
}

export interface SellerProfile {
  id: number;
  avatar_url?: string | null;
  accepts_messages: boolean;
  display_name: string;
  member_since: string | null;
  is_verified_dealer: boolean;
  dealer_page_slug: string | null;
  active_listings_count: number;
  deal_count: number;
  avg_rating: number | null;
  reviews: SellerReview[];
  listings: { count: number; next: string | null; previous: string | null; results: LocalListing[] };
}

/** GET /api/v1/local/dealers/<slug>/ (9.21). The phone is asked for separately. */
export interface PublicDealer {
  slug: string;
  name: string;
  description: string;
  city_name: string;
  region_name: string;
  address: string;
  working_hours: string;
  logo: string | null;
  seller_id: number;
  is_partner: boolean;
  has_phone: boolean;
  accepts_messages: boolean;
  active_listings_count: number;
  deal_count: number;
  avg_rating: number | null;
  reviews: SellerReview[];
  listings: SellerProfile['listings'];
}

export type DealerPageStatus = 'draft' | 'moderation' | 'published' | 'rejected' | 'blocked';

/** The dealer's own page in the cabinet. */
export interface MyDealerPage {
  name: string;
  description: string;
  city: number | null;
  city_option: CityOption | null;
  address: string;
  working_hours: string;
  logo: string | null;
  status: DealerPageStatus;
  moderation_comment: string;
  missing: ('name' | 'city')[];
  public_slug: string | null;
  has_phone: boolean;
}

export type MyDealerPagePatch = Partial<Pick<MyDealerPage, 'name' | 'description' | 'city' | 'address' | 'working_hours'>>;

/** Import estimate of a car similar to a private ad (4.12). No analog price or rates: estimate is null. */
export interface ImportEstimate {
  is_estimate: true;
  is_demo: boolean;
  rules_confirmed: boolean;
  /** Absent together while the server cache is down: the figure is shown, but a lead cannot refer to it. */
  calculation_id?: number;
  calculation_token?: string;
  total_usd_full: string;
  total_uah: string;
  rates_date: string;
  rates_updated_on: string | null;
  exchange_rate_warning: string | null;
  /** null: the car of the ad is not customs cleared, so the totals are not comparable. */
  difference_usd: string | null;
}
export interface ImportEstimateResponse {
  estimate: ImportEstimate | null;
  reason: string | null;
}

// Broker requests (task 2.3)
export type LeadStatus =
  | 'new' | 'in_progress' | 'contract' | 'car_bought' | 'in_transit'
  | 'customs' | 'delivered' | 'rejected' | 'spam';
export type LeadSource = 'calculator' | 'listing' | 'landing' | 'home' | 'local_listing' | 'ad_landing';
export type LeadContactMethod = 'phone' | 'telegram' | 'viber';
export type LeadNeededWhen = 'asap' | 'month' | 'three_months' | 'later';

export interface LeadCreate {
  name: string;
  phone: string;
  email?: string;
  contact_method?: LeadContactMethod;
  contact_handle?: string;
  comment?: string;
  source: LeadSource;
  landing_slug?: string;
  calculation_id?: number | null;
  calculation_token?: string;
  listing_id?: number | null;
  local_listing_id?: number;
  budget_usd?: string | null;
  needed_when?: LeadNeededWhen | '';
  city?: string;
  vehicle_label?: string;
  utm?: Record<string, string>;
  referrer?: string;
  entry_page_url?: string;
  page_url?: string;
  consent: boolean;
  partner_consent: boolean;
  // A separate consent to mailing (10.14); it is sent only when its text exists.
  marketing_consent?: boolean;
  // Anti-spam (task 1.6): the captcha token and the honeypot hidden field.
  captcha_token?: string;
  website?: string;
}

/**
 * What to show in the forms (10.14): whether mail works and the text of the mailing consent (empty: no
 * checkbox).
 */
export interface LeadEmailOptions {
  email_available: boolean;
  marketing_consent_text: string;
}

export interface LeadCreated {
  public_id: string;
  status: LeadStatus;
  created_at: string;
}

export interface Lead {
  id: number;
  public_id: string;
  status: LeadStatus;
  status_display: string;
  source: LeadSource;
  vehicle_label: string;
  total_usd: string | null;
  /** With customs payments, the same sum as total_uah; equals total_usd for old requests. */
  total_usd_full: string | null;
  total_uah: string | null;
  listing_id: number | null;
  created_at: string;
}

// The broker's cabinet (task 2.4)
export type LeadQualification = 'unrated' | 'hot' | 'cold';
export type LeadQuestionKey = 'q_budget_ok' | 'q_term_ok' | 'q_knows_repair' | 'q_ready_deposit';
export type LeadPartnerStatus = '' | 'no_answer' | 'thinking' | 'deposit' | 'bought' | 'rejected';

// email is returned only for oneself and the admin; for others — only the display name.
export interface BrokerStaffRef {
  id: number;
  name: string;
  email?: string;
}

export interface BrokerLeadRow {
  id: number;
  public_id: string;
  created_at: string;
  name: string;
  phone: string;
  contact_method: LeadContactMethod | '';
  status: LeadStatus;
  status_display: string;
  partner_status: LeadPartnerStatus;
  partner_status_display: string;
  qualification: LeadQualification;
  qualification_display: string;
  /** The public_id of the first request, if this is a repeat (10.13); otherwise null. */
  duplicate_of: string | null;
  total_usd: string | null;
  /** The full sum with customs clearance (10.1); for old requests = total_usd. */
  total_usd_full: string | null;
  total_uah: string | null;
  source: LeadSource;
  source_display: string;
  utm_source: string;
  first_response_at: string | null;
  assigned_to: BrokerStaffRef | null;
  car: string;
  /** The open «call» reminder (9.23); is_due: its time has come. */
  reminder: { remind_at: string; is_due: boolean } | null;
}

/** A note of a broker: the client never sees it. */
export interface BrokerLeadNote {
  id: number;
  text: string;
  author: BrokerStaffRef | null;
  created_at: string;
}

export interface BrokerLeadAssignment {
  id: number;
  created_at: string;
  by: BrokerStaffRef | null;
  from_user: BrokerStaffRef | null;
  to_user: BrokerStaffRef | null;
}

export interface BrokerLeadHistoryItem {
  id: number;
  from_status: string;
  from_status_display: string;
  to_status: string;
  to_status_display: string;
  changed_by: BrokerStaffRef | null;
  note: string;
  created_at: string;
}

export type DealCostKey =
  | 'auction_price_usd' | 'auction_fee_usd' | 'us_delivery_usd' | 'ocean_freight_usd' | 'eu_delivery_usd'
  | 'customs_usd' | 'ua_delivery_usd' | 'services_usd' | 'other_usd';

/** Money is a decimal string; percent is of the plan. Null: there is nothing to show or to compare. */
export interface DealFigures {
  plan: string | null;
  actual: string | null;
  difference: string | null;
  percent: string | null;
}

/** Plan against fact of a delivered car (9.52). */
export interface DealComparison {
  editable: boolean;
  has_calculation: boolean;
  /** Every line of the calculation has its fact, so the totals are compared. */
  complete: boolean;
  comment: string;
  lines: (DealFigures & { key: DealCostKey; label: string })[];
  total: DealFigures;
}

export interface BrokerLeadDetail extends BrokerLeadRow {
  email: string;
  contact_method_display: string;
  contact_handle: string;
  comment: string;
  budget_usd: string | null;
  needed_when: LeadNeededWhen | '';
  needed_when_display: string;
  city: string;
  utm: Record<string, string>;
  referrer: string;
  entry_page_url: string;
  page_url: string;
  calculation_snapshot: {
    created_at?: string;
    is_estimate?: boolean;
    inputs_snapshot?: Record<string, unknown>;
    rates_snapshot?: Record<string, unknown>;
    breakdown?: Record<string, unknown> & { repair?: RepairRange | null };
    total_usd?: string;
    total_usd_full?: string | null;
    total_uah?: string;
  };
  listing: { id: number; url: string } | null;
  history: BrokerLeadHistoryItem[];
  notes: BrokerLeadNote[];
  assignments: BrokerLeadAssignment[];
  /** Set when the client's data were erased: no notes or reminders any more. */
  anonymized_at: string | null;
  /** Null until the car is delivered. */
  deal_actual: DealComparison | null;
  allowed_transitions: LeadStatus[];
  partner_name: string;
  updated_at: string;
  q_budget_ok: boolean | null;
  q_term_ok: boolean | null;
  q_knows_repair: boolean | null;
  q_ready_deposit: boolean | null;
  attribution_until: string | null;
}

export interface BrokerLeadList extends PaginatedResponse<BrokerLeadRow> {
  new_count: number;
  /** Minutes to the first status change made by a person, median of 30 days. */
  median_response_minutes: number | null;
}

/** Trust pages (task 2.13): GET /api/v1/content/how-it-works/ and /faq/. Everything is plain text. */
export interface ImportStepItem {
  title: string;
  description: string;
  duration: string;
}

export interface FaqEntry {
  question: string;
  answer: string;
}

export interface HowItWorksData {
  published: boolean;
  steps: ImportStepItem[];
  faq: FaqEntry[];
}

export interface ServicePriceRow {
  service: string;
  price: string;
  currency: 'USD' | 'UAH' | 'EUR';
  payment_stage: string;
  refund_condition: string;
}

export interface ImportCaseRow {
  title: string;
  comment: string;
  planned_usd: string;
  actual_usd: string;
  difference_usd: string;
}

export interface LandingSelectionItem {
  slug: string;
  kind: 'budget' | 'electric';
  title: string;
  updated_at: string;
}

export interface LandingSelectionDetail extends LandingSelectionItem {
  intro: string;
  max_total_usd: string | null;
  results: LandingListItem[];
}

export interface ArticleData {
  title: string;
  body: string;
  updated_at: string;
}

export interface BlogCard {
  slug: string;
  title: string;
  summary: string;
  cover: string | null;
  published_at: string;
  updated_at: string;
}

export interface BlogArticle extends BlogCard {
  body: string;
}

export interface PriceTableRow {
  engine_cc: number;
  totals_usd: (string | null)[];
  customs_uah: (string | null)[];
}

/** Totals and customs «engine x model year», computed by the API. */
export interface PriceTableData {
  is_estimate: boolean;
  is_demo: boolean;
  rates_date: string;
  rates_valid_from: string | null;
  auction_price_usd: string;
  fuel_type: string;
  usd_to_uah: string;
  exchange_rate_date: string | null;
  years: number[];
  rows: PriceTableRow[];
  /** Only on /calculator, where `rows` are for a petrol engine. */
  diesel_rows?: PriceTableRow[];
}

// Model pages «Пригон з США» (task 2.16). The sums are Decimal strings; the front end calculates nothing.
export interface LandingListItem {
  slug: string;
  make: string;
  model: string;
  total_usd: string;
  total_usd_full?: string;
  total_uah: string;
  is_estimate: boolean;
  is_demo: boolean;
  rates_valid_from: string | null;
  /** At most one page: the home page shows its calculation as the example. */
  is_home_example: boolean;
  updated_at: string;
}

export interface LandingCalculation {
  is_estimate: boolean;
  is_demo: boolean;
  rules_confirmed: boolean;
  rates_valid_from: string | null;
  rates_date: string;
  fees_checked_on?: string | null;
  fees_stale?: boolean;
  exclusions?: string[];
  currency: string;
  local_currency: string;
  usd_to_uah: string;
  exchange_rate_date: string;
  total_usd: string;
  total_usd_full?: string;
  total_uah: string;
  breakdown: CalcBreakdown;
  applied_rates: CalcResult['applied_rates'];
  inputs: {
    auction_price_usd?: string;
    engine_cc?: number;
    fuel_type?: string;
    vehicle_year?: number;
    auction?: string;
    us_port?: string;
  } & Record<string, unknown>;
}

/** Ad page /l/<slug> (9.30). `price` is there only when a model page with a calculation is linked. */
export interface AdLanding {
  slug: string;
  title: string;
  subtitle: string;
  benefits: string[];
  price?: {
    vehicle: string;
    year: number;
    total_usd: string;
    total_uah: string;
    is_estimate: boolean;
    is_demo: boolean;
    rates_valid_from: string | null;
    exclusions: string[];
  };
}

export interface LandingDetail {
  slug: string;
  make: string;
  model: string;
  year_from: number | null;
  year_to: number | null;
  generation?: string;
  fuel_type?: string;
  engine_cc?: number;
  battery_capacity_kwh?: string;
  faq?: { question: string; answer: string }[];
  h1: string;
  intro: string;
  description: string;
  included_text: string;
  typical_term_text: string;
  meta_title: string;
  meta_description: string;
  updated_at: string;
  calculation: LandingCalculation;
  price_table?: PriceTableData;
}

/** A row of GET /api/v1/payments/mine/ (own payments; without the LiqPay fields). */
export interface PaymentHistoryItem {
  order_id: string;
  created_at: string;
  purpose: string;
  purpose_label: string;
  description: string;
  amount: string;
  currency: string;
  status: 'pending' | 'completed' | 'failed' | 'reversed';
  status_label: string;
  /** The money was not taken, so paying again is safe. */
  can_repeat: boolean;
  tariff: string | null;
  local_listing_id: number | null;
  local_listing_title: string | null;
}

/** 9.14: confirmation of one completed payment; not a fiscal receipt. */
export interface PaymentReceipt extends PaymentHistoryItem {
  paid_at: string | null;
}

/** The response of /api/v1/notifications/unsubscribe/<token>/ (without personal data). */
export interface UnsubscribeState {
  kind: string;
  topic: string;
  unsubscribed: boolean;
}

export type ContactMessageTopic = 'import' | 'listing' | 'site' | 'personal_data' | 'other';

export interface ContactMessageCreate {
  name?: string;
  /** Email or phone +380…; a number without the code is normalized by the server itself. */
  reply_to: string;
  topic: ContactMessageTopic;
  text: string;
  consent: boolean;
  captcha_token?: string;
  website?: string;
}
