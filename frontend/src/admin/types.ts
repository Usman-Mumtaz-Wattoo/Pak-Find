export interface AdminSummary {
  generated_at: string
  users_total: number
  users_by_role: Record<string, number>
  users_suspended: number
  users_unverified_email: number
  sellers_by_status: Record<string, number>
  products_active: number
  products_inactive: number
  brands_unverified: number
  orders_total: number
  orders_by_status: Record<string, number>
  orders_by_payment_status: Record<string, number>
  orders_last_14_days: { day: string; orders: number; order_value_paisa: number }[]
  cod_collected_paisa: number
  disputes_open: number
  product_reports_open: number
  review_reports_open: number
  refunds_due_count: number
  refunds_due_paisa: number
  commission_outstanding_paisa: number
  commission_payments_to_review: number
}

export interface AuditEntry {
  id: string
  actor_id?: string | null
  actor_role: string
  action: string
  entity_type: string
  entity_id?: string | null
  details: Record<string, unknown>
  request_id?: string | null
  created_at: string
}

export interface AdminUser {
  id: string
  email: string
  full_name: string
  phone_number?: string | null
  account_status: string
  is_email_verified: boolean
  roles: string[]
  created_at?: string | null
}

export interface SellerDocument {
  id: string
  document_type: string
  original_filename: string
  file_size_bytes: number
  mime_type: string
  review_status: string
  created_at?: string | null
}

export interface SellerProfile {
  id: string
  user_id: string
  business_name: string
  slug: string
  city: string
  primary_area: string
  description?: string | null
  business_phone?: string | null
  verification_status: string
  rejection_reason?: string | null
  pickup_enabled?: boolean
  documents?: SellerDocument[]
  delivery_zones?: { id: string; city: string; area_name: string; delivery_fee_paisa: number }[]
  created_at?: string | null
}

export interface AdminProduct {
  id: string
  title: string
  slug: string
  base_price_paisa: number
  is_active: boolean
  is_published: boolean
  seller_id: string
  seller_name?: string | null
  seller_status?: string | null
  category_name?: string | null
  stock_total: number
  created_at?: string | null
}

export interface AdminCategory {
  id: string
  name: string
  slug: string
  description?: string | null
  parent_id?: string | null
  is_active: boolean
  product_count: number
}

export interface BrandListing {
  id: string
  brand_id: string
  brand_name: string
  category_id: string
  title: string
  slug: string
  external_url: string
  price_paisa?: number | null
  source_type: string
  source_reference: string
  last_verified_at: string
  is_active: boolean
}

export interface OrderItem {
  id: string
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
  payment_status?: string
  payment_method?: string | null
  fulfilment_method?: string
  subtotal_paisa: number
  delivery_fee_paisa: number
  total_amount_paisa: number
  shipping_city?: string | null
  shipping_area?: string | null
  shipping_address?: string | null
  contact_phone: string
  created_at?: string | null
  delivered_at?: string | null
  items?: OrderItem[]
}

export interface Dispute {
  id: string
  order_id: string
  buyer_id: string
  seller_id: string
  reason: string
  description: string
  status: string
  resolution_notes?: string | null
  created_at?: string | null
  messages?: { id: string; sender_id: string; message_body: string; created_at?: string | null }[]
}

export interface ProductReport {
  id: string
  product_id: string
  reason: string
  details: string
  status: string
  review_action?: string | null
  review_note?: string | null
  created_at: string
}

export interface ReviewReport {
  id: string
  review_id: string
  reason: string
  details?: string | null
  status: string
  review_action?: string | null
  created_at: string
}

export interface Refund {
  id: string
  order_id: string
  dispute_id?: string | null
  kind: string
  amount_paisa: number
  reason: string
  status: string
  paid_method?: string | null
  paid_on?: string | null
  paid_reference?: string | null
  created_at?: string | null
}

export interface CommissionPayment {
  id: string
  seller_id: string
  amount_paisa: number
  credit_applied_paisa?: number
  paid_on: string
  payment_method: string
  reference: string
  status: string
  submitted_by_role: string
  evidence_note?: string | null
  review_note?: string | null
  commission_ids?: string[]
  attachments?: { id: string; original_filename: string }[]
  created_at?: string | null
}

export interface PlatformCommission {
  id: string
  order_id: string
  seller_id: string
  gross_amount_paisa: number
  commission_amount_paisa: number
  net_seller_amount_paisa: number
  commission_rate: string
  status: string
  created_at?: string | null
}
