/** Seller-side response shapes (mirror docs/openapi.json). Money is integer paisa. */

export interface DeliveryZone {
  id?: string
  city: string
  area_name: string
  delivery_fee_paisa: number
  estimated_delivery_days: number
  is_pickup_available: boolean
}

export interface SellerDocument {
  id: string
  document_type: string
  original_filename: string
  mime_type: string
  file_size_bytes: number
  review_status: string
  rejection_reason?: string | null
  created_at?: string | null
}

export interface SellerProfile {
  id: string
  user_id: string
  business_name: string
  slug: string
  description?: string | null
  city: string
  primary_area: string
  address?: string | null
  business_phone?: string | null
  pickup_enabled: boolean
  pickup_address?: string | null
  pickup_instructions?: string | null
  verification_status: string
  rejection_reason?: string | null
  delivery_zones: DeliveryZone[]
  documents: SellerDocument[]
  created_at?: string | null
}

export interface SellerVariant {
  id: string
  sku: string
  title: string
  price_paisa: number
  stock_quantity: number
  is_active: boolean
  is_default: boolean
  min_bargain_price_paisa?: number | null
  auto_bargain_allowance_paisa?: number | null
}

export interface SellerProduct {
  id: string
  slug: string
  title: string
  description: string
  category_id: string
  brand_id?: string | null
  base_price_paisa: number
  has_variants: boolean
  is_published: boolean
  is_active: boolean
  bargaining_enabled: boolean
  rating_average?: number | null
  rating_count?: number
  variants: SellerVariant[]
  images: { id: string; image_url: string; alt_text?: string | null; is_primary: boolean; display_order: number }[]
  created_at?: string | null
  updated_at?: string | null
}

export interface OrderItem {
  id: string
  product_id: string
  product_title?: string | null
  variant_title?: string | null
  quantity: number
  unit_price_paisa: number
  total_price_paisa: number
}

export interface Order {
  id: string
  order_number: string
  buyer_id: string
  seller_id: string
  status: string
  payment_status: string
  payment_method?: string | null
  fulfilment_method: string
  contact_phone: string
  buyer_contact_hidden?: boolean
  shipping_address?: string | null
  shipping_area?: string | null
  shipping_city?: string | null
  subtotal_paisa: number
  delivery_fee_paisa: number
  total_amount_paisa: number
  created_at?: string | null
  delivered_at?: string | null
  cancelled_at?: string | null
  payment_collected_at?: string | null
  courier_code?: string | null
  tracking_number?: string | null
  tracking_status?: string | null
  tracking_updated_at?: string | null
  items: OrderItem[]
}

export interface Refund {
  id: string
  kind: string
  status: string
  amount_paisa: number
  reason: string
  paid_on?: string | null
  created_at?: string | null
}

export interface EnquiryMessage {
  id: string
  sender_id: string
  message_body: string
  is_read?: boolean
  created_at?: string | null
}

export interface Enquiry {
  id: string
  product_id: string
  buyer_id: string
  subject: string
  status: string
  enquiry_type?: string
  question_topic?: string | null
  requested_attribute?: string | null
  confirmed_available?: boolean | null
  confirmed_at?: string | null
  created_at?: string | null
  messages: EnquiryMessage[]
}

export interface BargainOffer {
  id: string
  sender_id: string
  offered_price_paisa: number
  note?: string | null
  created_at?: string | null
}

export interface BargainSession {
  id: string
  product_id: string
  variant_id?: string | null
  buyer_id: string
  seller_id: string
  status: string
  original_price_paisa: number
  final_agreed_price_paisa?: number | null
  expires_at?: string | null
  created_at?: string | null
  offers: BargainOffer[]
}

export interface BalanceSummary {
  total_earned_paisa: number
  pending_balance_paisa: number
  eligible_for_payout_paisa: number
  settled_balance_paisa: number
  total_commission_paid_paisa: number
}

export interface LedgerEntry {
  date: string
  kind: string
  reference: string
  debit_paisa?: number
  credit_paisa?: number
  balance_paisa: number
}

export interface CommissionLedger {
  outstanding_paisa: number
  awaiting_verification_paisa: number
  on_hold_paisa: number
  available_credit_paisa?: number
  entries: LedgerEntry[]
}

export interface CommissionLine {
  commission_id: string
  order_id: string
  order_number: string
  accrued_at: string
  gross_amount_paisa: number
  commission_amount_paisa: number
  status: string
  commission_payment_id?: string | null
}

export interface CommissionStatement {
  period_start: string
  period_end: string
  accrued_in_period_paisa: number
  verified_payments_in_period_paisa: number
  outstanding_at_period_end_paisa: number
  accrued_lines: CommissionLine[]
  outstanding_lines: CommissionLine[]
}

export interface CommissionPayment {
  id: string
  amount_paisa: number
  payment_method: string
  reference: string
  paid_on: string
  status: string
  review_note?: string | null
  created_at?: string | null
  attachments?: { id: string; original_filename?: string }[]
}

export interface AppNotification {
  id: string
  title: string
  message: string
  notification_type: string
  is_read: boolean
  reference_id?: string | null
  created_at?: string | null
}

export const DOCUMENT_TYPES: { value: string; label: string }[] = [
  { value: 'cnic_front', label: 'CNIC (front)' },
  { value: 'cnic_back', label: 'CNIC (back)' },
  { value: 'ntn_certificate', label: 'NTN certificate' },
  { value: 'business_license', label: 'Business licence' },
  { value: 'utility_bill', label: 'Utility bill (shop address)' },
]
