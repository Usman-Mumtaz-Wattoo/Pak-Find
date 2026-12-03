import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { PriceComparison } from './PriceComparison'
import { ProductCard } from './ProductCard'
import { ProductActions } from './ProductActions'
import type { ProductSummary } from '../api/types'

const mockApi = vi.fn()
const mockUseAuth = vi.fn()

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client')
  return { ...actual, api: (...args: unknown[]) => mockApi(...args) }
})

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}))

vi.mock('../cart/CartContext', () => ({
  useCart: () => ({
    cart: null,
    count: 0,
    loading: false,
    isGuest: true,
    notices: [],
    refresh: vi.fn(),
    add: vi.fn(),
    setQuantity: vi.fn(),
    remove: vi.fn(),
    clear: vi.fn(),
    clearNotices: vi.fn(),
  }),
}))

const localProduct: ProductSummary = {
  id: 'prod-1',
  slug: 'black-kurta',
  title: 'Black Cotton Kurta',
  base_price_paisa: 350000,
  category_name: 'Fashion & Clothing',
  seller_name: 'Lahore Crafts',
  seller_city: 'Lahore',
  seller_area: 'Gulberg',
  seller_verification_status: 'verified',
  seller_slug: 'lahore-crafts',
  in_stock: true,
  availability_status: 'recently_confirmed',
  available_sizes: ['M', 'L'],
  available_colors: ['Black'],
  pickup_available: false,
  delivery_areas: [{ city: 'Lahore', area: 'Gulberg', fee_paisa: 20000, estimated_days: 2 }],
  estimated_delivery_paisa: 20000,
  estimated_total_paisa: 370000,
  delivery_status: 'known',
  primary_image_url: null,
  brand_name: 'Khaadi',
  brand_disclaimer: null,
  brand_relationship: 'independent_reseller',
  listing_type: 'local_shop',
  purchase_mode: 'pakfind_checkout',
  created_at: null,
}

const brandProduct: ProductSummary = {
  id: 'brand-1',
  slug: 'khaadi-official-kurta',
  title: 'Khaadi Official Kurta',
  base_price_paisa: 420000,
  category_name: 'Fashion & Clothing',
  seller_name: 'Khaadi',
  seller_city: 'Official Brand',
  seller_area: 'Pakistan',
  seller_verification_status: 'verified',
  in_stock: true,
  availability_status: 'recently_confirmed',
  source: 'official_brand',
  external_url: 'https://www.khaadi.com/kurta',
  delivery_status: 'external_brand',
  primary_image_url: null,
  brand_name: 'Khaadi',
  brand_disclaimer: null,
  brand_relationship: null,
  listing_type: 'official_brand',
  purchase_mode: 'external_brand_site',
  created_at: null,
}

describe('Unified search comparison & product cards', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('renders local shop total cost, sizes/colors, and official brand external link in PriceComparison', () => {
    render(
      <MemoryRouter>
        <PriceComparison items={[localProduct, brandProduct]} total={2} query="black kurta" />
      </MemoryRouter>,
    )
    expect(screen.getByText(/Est\. total Rs 3,700/)).toBeInTheDocument()
    expect(screen.getByText(/Sizes: M, L/)).toBeInTheDocument()
    expect(screen.getByText(/Colors: Black/)).toBeInTheDocument()
    expect(screen.getByText('Official Brand')).toBeInTheDocument()
    const ext = screen.getByRole('link', { name: /Visit brand site/ })
    expect(ext).toHaveAttribute('href', 'https://www.khaadi.com/kurta')
  })

  it('shows Delivery fee unknown when seller has no delivery areas or pickup', () => {
    const noDel: ProductSummary = {
      ...localProduct,
      id: 'prod-2',
      delivery_areas: [],
      estimated_delivery_paisa: null,
      estimated_total_paisa: null,
      delivery_status: 'unknown',
    }
    render(
      <MemoryRouter>
        <PriceComparison items={[noDel]} total={1} query="kurta" />
      </MemoryRouter>,
    )
    expect(screen.getByText('Delivery fee unknown')).toBeInTheDocument()
  })

  it('renders ProductCard for official brand with external store link', () => {
    render(
      <MemoryRouter>
        <ProductCard product={brandProduct} />
      </MemoryRouter>,
    )
    expect(screen.getByText('Official Brand')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Visit brand site/ })).toBeInTheDocument()
  })

  it('submits buyer question to Availability Assistant and renders honest rule-based label', async () => {
    mockUseAuth.mockReturnValue({ user: { id: 'u1', roles: ['buyer'] } })
    mockApi.mockResolvedValue({
      product_id: 'prod-1',
      product_title: 'Black Cotton Kurta',
      question_topic: 'size',
      resolution_status: 'awaiting_seller_confirmation',
      answer: 'I have sent a confirmation request to the seller.',
      availability_status: 'unconfirmed',
      available_sizes: ['M'],
      available_colors: ['Black'],
      seller_confirmation_requested: true,
      duplicate_prevented: false,
      enquiry_id: 'enq-1',
      provider_name: 'rule_based_assistant',
      ai_capability_status: 'pending_external_ai',
    })

    render(
      <MemoryRouter>
        <ProductActions productId="prod-1" productTitle="Black Cotton Kurta" isOwnProduct={false} />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByRole('button', { name: /Check availability & ask assistant/i }))
    fireEvent.change(screen.getByPlaceholderText(/Is size M/i), { target: { value: 'Is size M in stock?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Ask' }))

    await waitFor(() => {
      expect(screen.getByText('I have sent a confirmation request to the seller.')).toBeInTheDocument()
    })
    expect(screen.getByText(/Rule-based check \(external AI pending\)/)).toBeInTheDocument()
  })
})
