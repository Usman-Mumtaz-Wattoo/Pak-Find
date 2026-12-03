import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CompareProvider } from '../compare/CompareContext'
import { BuyBox } from '../components/BuyBox'
import { CompareButton } from '../components/CompareButton'
import { BargainsPage } from '../seller/InboxPages'
import { ProductFormPage } from '../seller/ProductPages'
import type { BargainSession } from '../seller/types'
import Compare from './Compare'
import Discover from './Discover'
import ShoppingAdvisor from './ShoppingAdvisor'
import type {
  AdvisorCartDraftResponse,
  AdvisorSession,
  AdvisorSessionWithTurnResponse,
  BargainAdviseResponse,
  ComparedProduct,
  ImageSearchResponse,
  Product,
  ProductSummary,
  SearchPage,
  UrlSearchResponse,
} from '../api/types'

const mockApi = vi.fn()
const mockUseAuth = vi.fn()
const mockRefreshCart = vi.fn()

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
    isGuest: false,
    notices: [],
    refresh: mockRefreshCart,
    add: vi.fn(),
    setQuantity: vi.fn(),
    remove: vi.fn(),
    clear: vi.fn(),
    clearNotices: vi.fn(),
  }),
}))

vi.mock('../wishlist/WishlistContext', () => ({
  useWishlistOptional: () => ({
    savedIds: new Set<string>(),
    items: [],
    loading: false,
    error: null,
    reload: vi.fn(),
    isSaved: () => false,
    toggle: vi.fn(),
    remove: vi.fn(),
  }),
}))

const sampleProductSummary: ProductSummary = {
  id: 'prod-1',
  slug: 'cotton-kurta',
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
  external_url: null,
  listing_type: 'local_shop',
  purchase_mode: 'pakfind_cart',
  price_status: 'verified_price',
  created_at: '2026-12-01T10:00:00Z',
}

describe('Phase 5B & 5C: Discovery, Comparison, Shopping Advisor & Bargaining AI', () => {
  beforeEach(() => {
    mockApi.mockReset()
    mockApi.mockResolvedValue(null)
    mockUseAuth.mockReset()
    mockRefreshCart.mockReset()
    sessionStorage.clear()
    mockUseAuth.mockReturnValue({ user: null, loading: false })
  })

  it('Discover sends new filters (gender, material, min_rating, availability_status, bargaining_only) and renders price_status badges', async () => {
    const page: SearchPage = {
      items: [sampleProductSummary],
      total: 1,
      page: 1,
      page_size: 24,
      total_pages: 1,
      available_brands: ['Khaadi'],
      available_cities: ['Lahore', 'Karachi'],
      applied_filters: {
        parser_mode: 'deterministic',
        residual_query: '',
        gender: 'women',
        material: 'Cotton',
      },
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/categories') return []
      if (path === '/search/cities') return ['Lahore', 'Karachi']
      if (path === '/search/products') return page
      return null
    })

    render(
      <MemoryRouter initialEntries={['/products']}>
        <CompareProvider>
          <Discover />
        </CompareProvider>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Black Cotton Kurta')).toBeInTheDocument()
    expect(screen.getByText('Verified price')).toBeInTheDocument()
    expect(screen.getByText((_, el) => el?.classList.contains('filter-chip') === true && /women/i.test(el.textContent ?? ''))).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('For / Gender'), { target: { value: 'women' } })
    fireEvent.change(screen.getByLabelText('Minimum rating'), { target: { value: '4' } })
    fireEvent.change(screen.getByLabelText('Availability status'), { target: { value: 'recently_confirmed' } })
    fireEvent.click(screen.getByLabelText('Accepts bargaining offers'))
    fireEvent.change(screen.getByLabelText('Material / Fabric'), { target: { value: 'Cotton' } })

    await waitFor(() => {
      const searchCalls = mockApi.mock.calls.filter((c) => c[0] === '/search/products')
      const lastQuery = (searchCalls[searchCalls.length - 1][1] as { query: Record<string, unknown> }).query
      expect(lastQuery.gender).toBe('women')
      expect(lastQuery.min_rating).toBe(4)
      expect(lastQuery.availability_status).toBe('recently_confirmed')
      expect(lastQuery.bargaining_only).toBe(true)
      expect(lastQuery.material).toBe('Cotton')
    })
  })

  it('Discover validates URL & Image search, calls POST /search/url and POST /search/image, and shows honest BLOCKED notice', async () => {
    const urlRes: UrlSearchResponse = {
      status: 'matched',
      metadata: {
        final_url: 'https://example.com/item',
        domain: 'example.com',
        title: 'Lawn Suit',
        brand: 'Sana Safinaz',
        extracted_price_text: '4500',
        extracted_currency: 'PKR',
      },
      search_query_used: 'Lawn Suit',
      external_price_verified: false,
      disclaimer: 'External brand price is not verified by PakFind.',
      items: [sampleProductSummary],
      total: 1,
    }
    const imageRes: ImageSearchResponse = {
      status: 'blocked',
      capability_status: 'BLOCKED',
      message: 'Visual similarity embeddings are not enabled yet.',
      image_sha256: 'abc123',
      required_infrastructure: ['CLIP embeddings', 'pgvector'],
      content_type: 'image/png',
      size_bytes: 2048,
      width: 200,
      height: 200,
      items: [sampleProductSummary],
      total: 1,
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/categories') return []
      if (path === '/search/cities') return ['Lahore']
      if (path === '/search/products') {
        return { items: [], total: 0, page: 1, page_size: 24, total_pages: 0, available_brands: [], available_cities: [] }
      }
      if (path === '/search/url') return urlRes
      if (path === '/search/image') return imageRes
      return null
    })

    render(
      <MemoryRouter initialEntries={['/products']}>
        <CompareProvider>
          <Discover />
        </CompareProvider>
      </MemoryRouter>,
    )

    // URL search validation + submission
    fireEvent.click(screen.getByRole('tab', { name: 'Search by URL' }))
    fireEvent.change(screen.getByLabelText('Product page URL'), { target: { value: 'not-a-url' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find on PakFind' }))
    expect(await screen.findByText('Enter a valid URL starting with https:// or http://.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Product page URL'), { target: { value: 'https://example.com/item' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find on PakFind' }))
    await waitFor(() => {
      expect(screen.getAllByText(/Lawn Suit/).length).toBeGreaterThan(0)
    })
    expect(mockApi).toHaveBeenCalledWith('/search/url', expect.objectContaining({ method: 'POST' }))

    // Image search validation + BLOCKED fallback
    fireEvent.click(screen.getByRole('tab', { name: 'Search by image' }))
    const fileInput = screen.getByLabelText('Product image (JPEG, PNG, WEBP)')
    const badFile = new File(['hello'], 'notes.txt', { type: 'text/plain' })
    fireEvent.change(fileInput, { target: { files: [badFile] } })
    expect(await screen.findByText('Only JPEG, PNG, or WEBP images are accepted.')).toBeInTheDocument()

    const goodFile = new File([new Uint8Array([137, 80, 78, 71])], 'kurta.png', { type: 'image/png' })
    fireEvent.change(fileInput, { target: { files: [goodFile] } })
    fireEvent.change(screen.getByLabelText('Keyword fallback hint (optional)'), { target: { value: 'black kurta' } })
    fireEvent.click(screen.getByRole('button', { name: 'Search with image' }))

    expect(await screen.findByText(/Visual similarity unavailable \(BLOCKED\):/)).toBeInTheDocument()
    expect(screen.getByText(/CLIP embeddings \+ pgvector/)).toBeInTheDocument()
    expect(mockApi).toHaveBeenCalledWith('/search/image', expect.objectContaining({ method: 'POST', form: expect.any(FormData) }))
  })

  it('CompareButton toggles items and Compare page renders GET /products/compare cheapest total and warnings', async () => {
    const compared: ComparedProduct[] = [
      {
        id: 'p1',
        slug: 'kurta-a',
        title: 'Kurta A',
        description: 'Cotton kurta',
        base_price_paisa: 300000,
        category_id: 'cat-1',
        has_variants: false,
        seller_name: 'Shop A',
        seller_city: 'Lahore',
        min_price_paisa: 300000,
        max_price_paisa: 300000,
        in_stock: true,
        availability_status: 'recently_confirmed',
        bargaining_enabled: true,
        pickup_available: true,
        rating_average: 4.5,
        rating_count: 10,
        estimated_delivery_paisa: 15000,
        estimated_total_paisa: 315000,
        is_cheapest_total: true,
        price_status: 'verified_price',
        comparison_warnings: ['Delivery estimated for Lahore'],
        images: [],
        variants: [{ id: 'v1', sku: 'KA-1', title: 'Default', price_paisa: 300000, stock_quantity: 5, is_active: true }],
      },
      {
        id: 'p2',
        slug: 'kurta-b',
        title: 'Kurta B',
        description: 'Lawn kurta',
        base_price_paisa: 350000,
        category_id: 'cat-1',
        has_variants: false,
        seller_name: 'Shop B',
        seller_city: 'Karachi',
        min_price_paisa: 350000,
        max_price_paisa: 350000,
        in_stock: true,
        availability_status: 'recently_confirmed',
        bargaining_enabled: false,
        pickup_available: false,
        rating_average: 4.0,
        rating_count: 4,
        estimated_delivery_paisa: 25000,
        estimated_total_paisa: 375000,
        is_cheapest_total: false,
        price_status: 'seller_reported',
        comparison_warnings: [],
        images: [],
        variants: [{ id: 'v2', sku: 'KB-1', title: 'Default', price_paisa: 350000, stock_quantity: 3, is_active: true }],
      },
    ]
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/search/cities') return ['Lahore', 'Karachi']
      if (path === '/products/compare') return compared
      return null
    })

    render(
      <MemoryRouter initialEntries={['/compare?ids=p1,p2']}>
        <CompareProvider>
          <CompareButton productId="p3" productSlug="kurta-c" productTitle="Kurta C" compact />
          <Routes>
            <Route path="/compare" element={<Compare />} />
          </Routes>
        </CompareProvider>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Kurta A')).toBeInTheDocument()
    expect(screen.getByText('Kurta B')).toBeInTheDocument()
    expect(screen.getByText('Delivery estimated for Lahore')).toBeInTheDocument()
    expect(screen.getAllByText('Cheapest total')).toHaveLength(1)

    const toggleBtn = screen.getByRole('button', { name: 'Add Kurta C to comparison' })
    fireEvent.click(toggleBtn)
    expect(screen.getByRole('button', { name: 'Remove Kurta C from comparison' })).toBeInTheDocument()
  })

  it('ShoppingAdvisor works for guests without storing anything', async () => {
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/search/cities') return ['Lahore']
      if (path === '/shopping-advisor/guest/turn') {
        return {
          session_id: null,
          reply: 'I found 1 matching product(s) in PakFind\'s verified catalog.',
          provider_name: 'deterministic_catalog_advisor',
          ai_capability_status: 'pending_external_ai',
          extracted_preferences: { color: 'black' },
          follow_up_questions: [],
          recommendations: [
            {
              product_id: 'prod-9',
              slug: 'black-kurta',
              title: 'Black Cotton Kurta',
              seller_name: 'Lahore Loom',
              seller_city: 'Lahore',
              price_paisa: 450000,
              in_stock: true,
              availability_status: 'recently_confirmed',
              listing_type: 'local_shop',
              reason: 'Matches black',
            },
          ],
        }
      }
      return null
    })
    const { unmount } = render(
      <MemoryRouter initialEntries={['/advisor?q=black%20kurta']}>
        <ShoppingAdvisor />
      </MemoryRouter>,
    )
    expect(screen.getByText('Not sure what to buy?')).toBeInTheDocument()
    expect(screen.getByLabelText('Your shopping request')).toHaveValue('black kurta')
    fireEvent.click(screen.getByRole('button', { name: /Start advising/ }))
    expect(await screen.findByText('Black Cotton Kurta')).toBeInTheDocument()
    expect(screen.getByText('Rs 4,500')).toBeInTheDocument()
    expect(mockApi).toHaveBeenCalledWith(
      '/shopping-advisor/guest/turn',
      expect.objectContaining({ method: 'POST', body: expect.objectContaining({ message: 'black kurta' }) }),
    )
    expect(mockApi).not.toHaveBeenCalledWith('/shopping-advisor/sessions', expect.anything())
    unmount()
  })

  it('ShoppingAdvisor saves sessions for signed-in buyers and requires explicit buyer confirmation before adding cart draft', async () => {

    mockUseAuth.mockReturnValue({ user: { id: 'u1', full_name: 'Amina', roles: ['buyer'] }, loading: false })
    const session: AdvisorSession = {
      id: 'sess-1',
      title: 'Wedding Outfit',
      status: 'active',
      budget_min_paisa: 200000,
      budget_max_paisa: 1000000,
      preferred_city: 'Lahore',
      extracted_preferences: { city: 'Lahore' },
      messages: [
        { id: 'm1', role: 'user', content: 'Pastel dress in Lahore', created_at: '2026-12-01T10:00:00Z' },
        { id: 'm2', role: 'assistant', content: 'Here is a verified local match.', created_at: '2026-12-01T10:00:01Z' },
      ],
      created_at: '2026-12-01T10:00:00Z',
      updated_at: '2026-12-01T10:00:01Z',
    }
    const createdRes: AdvisorSessionWithTurnResponse = {
      session,
      initial_turn: {
        session_id: 'sess-1',
        reply: 'Here is a verified local match.',
        extracted_preferences: { city: 'Lahore' },
        follow_up_questions: ['Do you prefer silk or cotton?'],
        recommendations: [
          {
            product_id: 'prod-1',
            slug: 'pastel-dress',
            title: 'Pastel Embroidered Dress',
            seller_name: 'Lahore Boutique',
            seller_city: 'Lahore',
            price_paisa: 750000,
            in_stock: true,
            availability_status: 'recently_confirmed',
            listing_type: 'local_shop',
            reason: 'Matches pastel + Lahore + under Rs 10,000',
          },
        ],
        ai_capability_status: 'pending_external_ai',
        provider_name: 'deterministic_catalog_advisor',
      },
    }
    const previewRes: AdvisorCartDraftResponse = {
      session_id: 'sess-1',
      buyer_confirmed: false,
      lines: [
        {
          product_id: 'prod-1',
          title: 'Pastel Embroidered Dress',
          quantity: 1,
          unit_price_paisa: 750000,
          line_total_paisa: 750000,
          in_stock: true,
          added_to_cart: false,
        },
      ],
      estimated_subtotal_paisa: 750000,
      message: 'Preview ready. Confirm to add to cart.',
    }
    const confirmedRes: AdvisorCartDraftResponse = {
      ...previewRes,
      buyer_confirmed: true,
      lines: [{ ...previewRes.lines[0], added_to_cart: true }],
      message: 'Added 1 item to your cart.',
    }

    mockApi.mockImplementation(async (path: string, opts?: { method?: string; body?: { buyer_confirmed?: boolean } }) => {
      if (path === '/search/cities') return ['Lahore']
      if (path === '/shopping-advisor/sessions' && !opts?.method) return []
      if (path === '/shopping-advisor/sessions' && opts?.method === 'POST') return createdRes
      if (path === '/shopping-advisor/sessions/sess-1/cart-draft') {
        return opts?.body?.buyer_confirmed ? confirmedRes : previewRes
      }
      return null
    })

    render(
      <MemoryRouter initialEntries={['/advisor']}>
        <ShoppingAdvisor />
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText('Your shopping request'), { target: { value: 'Pastel dress in Lahore' } })
    fireEvent.click(screen.getByRole('button', { name: /Start advising/ }))

    expect(await screen.findByText('Deterministic Catalog Advisor (External LLM pending)')).toBeInTheDocument()
    expect(screen.getByText('Pastel Embroidered Dress')).toBeInTheDocument()

    // Select item & preview first (buyer_confirmed: false -> cart NOT refreshed)
    fireEvent.click(screen.getByRole('checkbox'))
    fireEvent.click(screen.getByRole('button', { name: 'Preview cart draft' }))
    expect(await screen.findByText('Preview ready. Confirm to add to cart.')).toBeInTheDocument()
    expect(mockApi).toHaveBeenCalledWith(
      '/shopping-advisor/sessions/sess-1/cart-draft',
      expect.objectContaining({ method: 'POST', body: { items: [{ product_id: 'prod-1', quantity: 1 }], buyer_confirmed: false } }),
    )
    expect(mockRefreshCart).not.toHaveBeenCalled()

    // Explicit buyer confirmation -> buyer_confirmed: true -> cart refreshed
    fireEvent.click(screen.getByRole('button', { name: /Confirm & add selected to cart/i }))
    expect(await screen.findByText('Added 1 item to your cart.')).toBeInTheDocument()
    expect(mockApi).toHaveBeenCalledWith(
      '/shopping-advisor/sessions/sess-1/cart-draft',
      expect.objectContaining({ method: 'POST', body: { items: [{ product_id: 'prod-1', quantity: 1 }], buyer_confirmed: true } }),
    )
    expect(mockRefreshCart).toHaveBeenCalledTimes(1)
  })

  it('BuyBox submits bargain quantity and shows honest deterministic AI Bargaining Assistant advice', async () => {
    mockUseAuth.mockReturnValue({ user: { id: 'buyer-1', roles: ['buyer'] }, loading: false })
    const product: Product = {
      id: 'prod-1',
      slug: 'cotton-kurta',
      title: 'Black Cotton Kurta',
      description: 'Soft cotton',
      category_id: 'cat-1',
      base_price_paisa: 350000,
      has_variants: false,
      bargaining_enabled: true,
      rating_average: 4.5,
      rating_count: 2,
      images: [],
      variants: [{ id: 'var-1', sku: 'CK-1', title: 'Default', price_paisa: 350000, stock_quantity: 5, is_active: true }],
    }
    const adviseRes: BargainAdviseResponse = {
      role: 'buyer',
      product_id: 'prod-1',
      product_title: 'Black Cotton Kurta',
      quantity: 1,
      listed_price_paisa: 350000,
      suggested_offer_paisa: 300000,
      comparable_listings_count: 3,
      comparable_min_paisa: 280000,
      comparable_median_paisa: 320000,
      price_assessment: 'Fair market range.',
      strategy_explanation: 'Start near Rs 3,000.',
      draft_messages: ['Could you do Rs 3,000 please?'],
      acceptance_guaranteed: false,
      ai_capability_status: 'pending_external_ai',
      provider_name: 'deterministic_bargain_advisor',
      autonomous_action_taken: false,
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/bargains/assistant/advise') return adviseRes
      if (path === '/bargains') return { id: 'b-1' }
      return null
    })

    render(
      <MemoryRouter>
        <BuyBox product={product} />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Get AI bargain advice' }))
    fireEvent.change(screen.getByPlaceholderText('Your budget (Rs, optional)'), { target: { value: '3000' } })
    fireEvent.click(screen.getByRole('button', { name: 'Advise me' }))

    expect(await screen.findByText('Deterministic advisor (external AI pending)')).toBeInTheDocument()
    expect(screen.getByText(/Advisory only \(no offer submitted automatically/)).toBeInTheDocument()
    expect(mockApi).toHaveBeenCalledWith(
      '/bargains/assistant/advise',
      expect.objectContaining({
        method: 'POST',
        body: expect.objectContaining({ role: 'buyer', product_id: 'prod-1', buyer_budget_paisa: 300000 }),
      }),
    )

    fireEvent.click(screen.getByRole('button', { name: 'Use in offer' }))
    fireEvent.change(screen.getByRole('spinbutton', { name: /Quantity/, hidden: true }), { target: { value: '2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send offer', hidden: true }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith(
        '/bargains',
        expect.objectContaining({
          method: 'POST',
          body: expect.objectContaining({ product_id: 'prod-1', variant_id: 'var-1', quantity: 2, offered_price_paisa: 300000 }),
        }),
      )
    })
  })

  it('Seller BargainsPage loads AI advice and ProductFormPage validates & submits per-variant min_bargain_price_paisa', async () => {
    mockUseAuth.mockReturnValue({ user: { id: 'seller-1', roles: ['seller'] }, loading: false })
    const bargain: BargainSession = {
      id: 'b-1',
      product_id: 'prod-1',
      variant_id: 'var-1',
      buyer_id: 'buyer-1',
      seller_id: 'seller-1',
      status: 'open',
      original_price_paisa: 350000,
      final_agreed_price_paisa: null,
      expires_at: null,
      created_at: '2026-12-01T10:00:00Z',
      offers: [{ id: 'o-1', sender_id: 'buyer-1', offered_price_paisa: 280000, note: 'Discount?', created_at: '2026-12-01T10:00:00Z' }],
    }
    const sellerAdvice: BargainAdviseResponse = {
      role: 'seller',
      product_id: 'prod-1',
      product_title: 'Black Cotton Kurta',
      quantity: 1,
      listed_price_paisa: 350000,
      suggested_offer_paisa: 320000,
      comparable_listings_count: 2,
      comparable_min_paisa: 300000,
      comparable_median_paisa: 340000,
      price_assessment: 'Offer is 20% below list.',
      strategy_explanation: 'Counter at Rs 3,200.',
      draft_messages: ['We can meet at Rs 3,200.'],
      acceptance_guaranteed: false,
      ai_capability_status: 'pending_external_ai',
      provider_name: 'deterministic_bargain_advisor',
      autonomous_action_taken: false,
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/products/me') return [{ id: 'prod-1', title: 'Black Cotton Kurta' }]
      if (path === '/bargains/seller') return [bargain]
      if (path === '/bargains/assistant/advise') return sellerAdvice
      if (path === '/categories') return [{ id: 'cat-1', name: 'Fashion', slug: 'fashion', is_active: true, parent_id: null }]
      if (path === '/brands') return []
      if (path === '/products') return { id: 'prod-new' }
      return null
    })

    const { unmount } = render(
      <MemoryRouter>
        <BargainsPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText('Black Cotton Kurta')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Get AI advice' }))
    expect(await screen.findByText('Offer is 20% below list.')).toBeInTheDocument()
    expect(mockApi).toHaveBeenCalledWith(
      '/bargains/assistant/advise',
      expect.objectContaining({
        method: 'POST',
        body: expect.objectContaining({ role: 'seller', session_id: 'b-1', incoming_offer_paisa: 280000 }),
      }),
    )
    unmount()

    render(
      <MemoryRouter initialEntries={['/seller/products/new']}>
        <Routes>
          <Route path="/seller/products/new" element={<ProductFormPage />} />
          <Route path="/seller/products" element={<div>Products list</div>} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { name: 'Add a product' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Product name'), { target: { value: 'Silk Scarf' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Pure silk scarf' } })
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'cat-1' } })
    fireEvent.change(screen.getByLabelText('Price (Rs)'), { target: { value: '2000' } })
    fireEvent.click(screen.getByLabelText(/This product comes in options/))

    fireEvent.change(screen.getByLabelText('Code (SKU)'), { target: { value: 'SS-RED' } })
    fireEvent.change(screen.getByLabelText('Option name'), { target: { value: 'Red' } })
    fireEvent.change(screen.getByLabelText('Stock'), { target: { value: '4' } })
    fireEvent.change(screen.getByLabelText('Min offer (Rs, private)'), { target: { value: '2500' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add product' }))

    expect(await screen.findByText("Option 1: lowest bargaining price must be below that option's price.")).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Min offer (Rs, private)'), { target: { value: '1500' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add product' }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith(
        '/products',
        expect.objectContaining({
          method: 'POST',
          body: expect.objectContaining({
            bargaining_enabled: true,
            variants: [
              expect.objectContaining({
                sku: 'SS-RED',
                price_paisa: 200000,
                min_bargain_price_paisa: 150000,
              }),
            ],
          }),
        }),
      )
    })
  })
})
