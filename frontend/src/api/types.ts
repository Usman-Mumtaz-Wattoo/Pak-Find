/** Response shapes used by the frontend (mirrors docs/openapi.json). Money is integer paisa. */

export type Role = 'buyer' | 'seller' | 'admin'

export interface User {
  id: string
  email: string
  full_name: string
  phone_number?: string | null
  is_email_verified: boolean
  is_phone_verified: boolean
  account_status: string
  roles: Role[]
  created_at?: string | null
}

export interface CodeSent {
  message: string
  delivery: 'queued' | 'accepted' | 'logged' | 'not_sent'
  destination?: string | null
  resend_after_seconds: number
  expires_in_seconds: number
}

export interface Message {
  message: string
}

export interface Category {
  id: string
  name: string
  slug: string
  description?: string | null
  parent_id?: string | null
  is_active: boolean
  children?: Category[]
}

export interface Brand {
  id: string
  name: string
  slug: string
  official_domain?: string | null
  logo_url?: string | null
  is_verified: boolean
  is_active: boolean
}

export interface DeliveryArea {
  city: string
  area: string
  fee_paisa: number
  estimated_days?: number | null
}

export interface ProductSummary {
  id: string
  slug: string
  title: string
  base_price_paisa: number | null
  category_name: string
  seller_name: string
  seller_city: string
  seller_area: string
  seller_verification_status: string
  seller_slug?: string | null
  in_stock?: boolean
  availability_status?: 'recently_confirmed' | 'confirmed_unavailable' | 'unconfirmed' | 'outdated'
  availability_confirmed_at?: string | null
  availability_source?: string | null
  available_sizes?: string[]
  available_colors?: string[]
  is_sample?: boolean
  source?: 'pakfind' | 'official_brand'
  external_url?: string | null
  source_type?: string | null
  pickup_available?: boolean
  delivery_areas?: DeliveryArea[]
  estimated_delivery_paisa?: number | null
  estimated_total_paisa?: number | null
  delivery_status?: 'known' | 'pickup_only' | 'unknown' | 'external_brand'
  primary_image_url: string | null
  brand_name: string | null
  brand_disclaimer: string | null
  brand_relationship: string | null
  listing_type: string
  purchase_mode: string
  price_status?: 'verified_price' | 'seller_reported' | 'external_price' | 'unavailable'
  relevance_score?: number | null
  created_at: string | null
}

export interface ParsedQuerySummary {
  parser_mode: string
  residual_query: string
  product_type?: string | null
  category_hint?: string | null
  brand_hint?: string | null
  gender?: string | null
  material?: string | null
  recipient?: string | null
  use_case?: string | null
  availability_intent?: string | null
  seller_type_hint?: string | null
  min_price_paisa?: number | null
  max_price_paisa?: number | null
  budget_preference?: string | null
  color?: string | null
  size?: string | null
  city?: string | null
  occasion?: string | null
  style?: string | null
  specifications?: string[]
}

export interface SearchPage {
  items: ProductSummary[]
  total: number
  page: number
  page_size: number
  total_pages: number
  available_brands: string[]
  available_cities: string[]
  applied_filters?: ParsedQuerySummary | null
}

export interface AssistantAskResponse {
  product_id: string
  product_title: string
  question_topic: string
  resolution_status: 'answered_from_verified_listing' | 'awaiting_seller_confirmation' | 'confirmed_unavailable'
  answer: string
  availability_status: string
  availability_confirmed_at?: string | null
  availability_source?: string | null
  available_sizes: string[]
  available_colors: string[]
  seller_confirmation_requested: boolean
  duplicate_prevented: boolean
  enquiry_id?: string | null
  provider_name: string
  ai_capability_status: string
}

export interface Variant {
  id: string
  sku: string
  title: string
  price_paisa: number
  stock_quantity: number
  is_active: boolean
  is_default?: boolean
}

export interface ProductImage {
  id: string
  image_url: string
  alt_text?: string | null
  is_primary: boolean
  display_order: number
}

export interface Product {
  id: string
  slug: string
  title: string
  description: string
  base_price_paisa: number
  category_id: string
  has_variants: boolean
  bargaining_enabled?: boolean
  rating_average?: number | null
  rating_count?: number
  seller?: { id: string; business_name: string; slug: string; city: string; verification_status: string } | null
  brand_tag?: { brand_id: string; brand_name: string; disclaimer: string } | null
  variants: Variant[]
  images: ProductImage[]
  created_at?: string | null
}

export interface ComparedProduct extends Product {
  min_price_paisa: number
  max_price_paisa: number
  in_stock: boolean
  category_name?: string | null
  seller_name?: string
  seller_city?: string
  seller_slug?: string | null
  brand_name?: string | null
  availability_status?: string
  availability_confirmed_at?: string | null
  price_status?: string
  pickup_available?: boolean
  estimated_delivery_paisa?: number | null
  estimated_total_paisa?: number | null
  delivery_status?: 'known' | 'pickup_only' | 'unknown' | 'external_brand' | string
  is_cheapest_total?: boolean | null
  comparison_warnings?: string[]
}

export interface ExtractedUrlMetadata {
  final_url: string
  domain: string
  title?: string | null
  description?: string | null
  brand?: string | null
  image_url?: string | null
  extracted_price_text?: string | null
  extracted_currency?: string | null
}

export interface UrlSearchResponse {
  status: string
  metadata: ExtractedUrlMetadata
  search_query_used: string
  external_price_verified: boolean
  disclaimer: string
  items: ProductSummary[]
  total: number
}

export interface ImageSearchResponse {
  status: string
  capability_status: 'BLOCKED' | string
  message: string
  image_sha256: string
  content_type: string
  size_bytes: number
  width?: number | null
  height?: number | null
  required_infrastructure: string[]
  items: ProductSummary[]
  total: number
}

export interface AdvisorRecommendationItem {
  product_id: string
  title: string
  slug: string
  price_paisa?: number | null
  seller_name: string
  seller_city: string
  in_stock: boolean
  availability_status: string
  listing_type: string
  reason: string
  primary_image_url?: string | null
  external_url?: string | null
}

export interface AdvisorMessage {
  id: string
  role: 'user' | 'assistant' | string
  content: string
  recommended_product_ids?: string[] | null
  created_at: string
}

export interface AdvisorTurnResponse {
  session_id: string | null
  reply: string
  provider_name: string
  ai_capability_status: string
  extracted_preferences: Record<string, unknown>
  recommendations: AdvisorRecommendationItem[]
  follow_up_questions: string[]
}

export interface AdvisorSession {
  id: string
  title: string
  status: string
  budget_min_paisa?: number | null
  budget_max_paisa?: number | null
  preferred_city?: string | null
  extracted_preferences?: Record<string, unknown> | null
  messages: AdvisorMessage[]
  created_at: string
  updated_at: string
}

export interface AdvisorSessionWithTurnResponse {
  session: AdvisorSession
  initial_turn?: AdvisorTurnResponse | null
}

export interface AdvisorCartDraftLine {
  product_id: string
  variant_id?: string | null
  title: string
  unit_price_paisa: number
  quantity: number
  line_total_paisa: number
  in_stock: boolean
  added_to_cart: boolean
}

export interface AdvisorCartDraftResponse {
  session_id: string
  buyer_confirmed: boolean
  lines: AdvisorCartDraftLine[]
  estimated_subtotal_paisa: number
  message: string
}

export interface BargainAdviseResponse {
  role: 'buyer' | 'seller'
  product_id: string
  product_title: string
  listed_price_paisa: number
  quantity: number
  comparable_listings_count: number
  comparable_min_paisa?: number | null
  comparable_median_paisa?: number | null
  price_assessment: string
  suggested_offer_paisa?: number | null
  strategy_explanation: string
  draft_messages: string[]
  acceptance_guaranteed: boolean
  autonomous_action_taken: boolean
  provider_name: string
  ai_capability_status: string
}

export interface SellerDashboardMetrics {
  seller_id: string
  business_name: string
  verification_status: string
  generated_at: string
  products_total: number
  products_active: number
  products_out_of_stock: number
  orders_total: number
  orders_by_status: Record<string, number>
  revenue_delivered_paisa: number
  cod_collected_paisa: number
  open_enquiries_count: number
  active_bargains_count: number
  open_disputes_count: number
}

export interface SellerPublic {
  id: string
  business_name: string
  slug: string
  city: string
  primary_area: string
  description?: string | null
  verification_status: string
  whatsapp_url?: string | null
  rating_average?: number | null
  rating_count?: number
  pickup_enabled?: boolean
  pickup_address?: string | null
  delivery_zones?: { id: string; city: string; area_name: string; delivery_fee_paisa: number; estimated_delivery_days?: number | null }[]
}

export interface ReviewSummary {
  average: number | null
  count: number
}

export interface WishlistItem {
  id: string
  product_id: string
  product_title: string
  product_slug: string
  base_price_paisa: number
  seller_name: string
  seller_city: string
  in_stock: boolean
  primary_image_url?: string | null
  created_at: string
}

export interface WishlistResponse {
  items: WishlistItem[]
  total: number
}

export interface SavedAddress {
  id: string
  user_id: string
  label: string
  recipient_name: string
  phone_number: string
  city: string
  area: string
  address_line: string
  postal_code?: string | null
  delivery_notes?: string | null
  is_default: boolean
  created_at?: string | null
  updated_at?: string | null
}

export interface RecentSearch {
  id: string
  query_text: string
  city?: string | null
  category_slug?: string | null
  result_count: number
  searched_at: string
}

export interface RecentlyViewedItem {
  id: string
  product_id: string
  product_title: string
  product_slug: string
  base_price_paisa: number
  primary_image_url?: string | null
  in_stock: boolean
  viewed_at: string
}

export interface GatewayCapability {
  gateway: string
  configured: boolean
  mode: string
  required_env_vars: string[]
}

export interface CourierCapability {
  courier: string
  configured: boolean
  required_env_vars: string[]
  message: string
}

export interface VideoReel {
  id: string
  seller_id: string
  product_id: string
  title: string
  caption?: string | null
  video_url: string
  thumbnail_url?: string | null
  duration_seconds?: number | null
  moderation_status: string
  view_count: number
  is_active: boolean
  product_title?: string | null
  product_slug?: string | null
  seller_name?: string | null
  seller_city?: string | null
  created_at?: string | null
}

export interface PaymentProtectionRecord {
  id: string
  order_id: string
  protection_status: string
  protected_amount_paisa: number
  custody_mode: string
  provider_reference?: string | null
  released_at?: string | null
  refunded_at?: string | null
}
