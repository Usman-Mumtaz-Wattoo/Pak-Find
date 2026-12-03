import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { CompareProvider } from '../compare/CompareContext'
import { OrderDetailPage } from '../seller/OrderPages'
import type { Order as SellerOrder } from '../seller/types'
import { AccountActivity } from './AccountActivity'
import Discover from './Discover'
import Reels from './Reels'
import { CheckoutPage } from './Shop'
import type { GatewayCapability, ImageSearchResponse, PaymentProtectionRecord, VideoReel } from '../api/types'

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
    cart: {
      items: [
        {
          id: 'ci-1',
          product_id: 'prod-1',
          variant_id: 'var-1',
          quantity: 1,
          product_title: 'Cotton Kurta',
          product_slug: 'cotton-kurta',
          seller_id: 'seller-1',
          seller_name: 'Lahore Crafts',
          seller_slug: 'lahore-crafts',
          unit_price_paisa: 350000,
          list_price_paisa: 350000,
          total_price_paisa: 350000,
          available_stock: 5,
        },
      ],
      total_items: 1,
      total_amount_paisa: 350000,
    },
    count: 1,
    loading: false,
    isGuest: false,
    notices: [],
    refresh: vi.fn(),
    add: vi.fn(),
    setQuantity: vi.fn(),
    remove: vi.fn(),
    clear: vi.fn(),
    clearNotices: vi.fn(),
  }),
}))

describe('Part 2 Frontend Integrations: Reels, Local Visual Similarity, Gateways, Courier Tracking & Protection', () => {
  beforeEach(() => {
    mockApi.mockReset()
    mockApi.mockResolvedValue(null)
    mockUseAuth.mockReset()
    mockUseAuth.mockReturnValue({
      user: { id: 'buyer-1', email: 'buyer@pakfind.pk', full_name: 'Amina', roles: ['buyer'] },
      loading: false,
    })
  })

  it('Reels renders public product reels and allows sellers to publish a new reel', async () => {
    mockUseAuth.mockReturnValue({
      user: { id: 'seller-1', email: 'seller@pakfind.pk', full_name: 'Tariq', roles: ['seller'] },
      loading: false,
    })
    const reel: VideoReel = {
      id: 'reel-1',
      seller_id: 'seller-1',
      product_id: 'prod-1',
      title: 'Lawn Suit Showcase',
      caption: 'Breathable summer lawn',
      video_url: '/api/v1/media/vid-1',
      moderation_status: 'approved',
      view_count: 12,
      is_active: true,
      product_title: 'Summer Lawn Suit',
      product_slug: 'summer-lawn-suit',
      seller_name: 'Lahore Crafts',
      seller_city: 'Lahore',
    }
    mockApi.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === '/search/cities') return ['Lahore']
      if (path === '/reels' && !opts?.method) return [reel]
      if (path === '/products/me') return [{ id: 'prod-1', title: 'Summer Lawn Suit' }]
      if (path === '/reels' && opts?.method === 'POST') return { ...reel, id: 'reel-2', title: 'New Reel' }
      return null
    })

    render(
      <MemoryRouter>
        <Reels />
      </MemoryRouter>,
    )

    expect(await screen.findByText('Lawn Suit Showcase')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Product'), { target: { value: 'prod-1' } })
    fireEvent.change(screen.getByLabelText('Reel title'), { target: { value: 'New Reel' } })
    fireEvent.change(screen.getByLabelText('Video URL (or upload MP4/WebM)'), { target: { value: 'https://cdn.example.com/reel.mp4' } })
    fireEvent.click(screen.getByRole('button', { name: 'Publish reel' }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith(
        '/reels',
        expect.objectContaining({
          method: 'POST',
          body: expect.objectContaining({ product_id: 'prod-1', title: 'New Reel' }),
        }),
      )
    })
  })

  it('Discover distinguishes visual_similarity_local from BLOCKED fallback', async () => {
    const imgRes: ImageSearchResponse = {
      status: 'ok',
      capability_status: 'visual_similarity_local',
      message: 'Matched 1 visually similar product(s) using local perceptual image vectors.',
      image_sha256: 'abc',
      content_type: 'image/png',
      size_bytes: 1024,
      width: 64,
      height: 64,
      required_infrastructure: [],
      items: [],
      total: 1,
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/categories') return []
      if (path === '/search/cities') return ['Lahore']
      if (path === '/search/recent') return []
      if (path === '/search/products') return { items: [], total: 0, page: 1, page_size: 24, total_pages: 0, available_brands: [], available_cities: [] }
      if (path === '/search/image') return imgRes
      return null
    })

    render(
      <MemoryRouter initialEntries={['/products']}>
        <CompareProvider>
          <Discover />
        </CompareProvider>
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('tab', { name: 'Search by image' }))
    const fileInput = screen.getByLabelText('Product image (JPEG, PNG, WEBP)')
    const goodFile = new File([new Uint8Array([137, 80, 78, 71])], 'sample.png', { type: 'image/png' })
    fireEvent.change(fileInput, { target: { files: [goodFile] } })
    fireEvent.click(screen.getByRole('button', { name: 'Search with image' }))

    expect(await screen.findByText(/Visual similarity \(local feature vectors\):/)).toBeInTheDocument()
  })

  it('CheckoutPage displays honest gateway capability status and Seller OrderDetailPage assigns courier tracking', async () => {
    const gateways: GatewayCapability[] = [
      { gateway: 'cod', configured: true, mode: 'live', required_env_vars: [] },
      { gateway: 'jazzcash', configured: false, mode: 'unconfigured', required_env_vars: ['JAZZCASH_MERCHANT_ID'] },
    ]
    const sellerOrder: SellerOrder = {
      id: 'ord-1',
      order_number: 'PF-2001',
      buyer_id: 'buyer-1',
      seller_id: 'seller-1',
      status: 'processing',
      payment_status: 'pending',
      payment_method: 'cod',
      fulfilment_method: 'delivery',
      contact_phone: '03001234567',
      subtotal_paisa: 350000,
      delivery_fee_paisa: 20000,
      total_amount_paisa: 370000,
      created_at: '2026-12-01T10:00:00Z',
      items: [{ id: 'oi-1', product_id: 'prod-1', product_title: 'Kurta', quantity: 1, unit_price_paisa: 350000, total_price_paisa: 350000 }],
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/addresses') return []
      if (path === '/payments/gateways') return gateways
      if (path === '/sellers/lahore-crafts') return { id: 'seller-1', business_name: 'Lahore Crafts', slug: 'lahore-crafts', delivery_zones: [] }
      if (path === '/orders/ord-1') return sellerOrder
      if (path === '/orders/ord-1/refunds') return []
      if (path === '/orders/ord-1/shipment') return { order_id: 'ord-1', order_number: 'PF-2001', order_status: 'processing', courier_code: 'tcs', tracking_number: 'TCS-9988' }
      return null
    })

    const { unmount } = render(
      <MemoryRouter>
        <CheckoutPage />
      </MemoryRouter>,
    )
    expect(await screen.findByText(/JAZZCASH: requires merchant credentials/)).toBeInTheDocument()
    unmount()

    render(
      <MemoryRouter initialEntries={['/seller/orders/ord-1']}>
        <Routes>
          <Route path="/seller/orders/:id" element={<OrderDetailPage />} />
        </Routes>
      </MemoryRouter>,
    )
    expect(await screen.findByRole('button', { name: 'Assign courier tracking' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Assign courier tracking' }))
    fireEvent.change(screen.getByLabelText(/Tracking number/), { target: { value: 'TCS-9988' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save tracking', hidden: true }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith(
        '/orders/ord-1/shipment',
        expect.objectContaining({
          method: 'POST',
          body: expect.objectContaining({ courier_code: 'tcs', tracking_number: 'TCS-9988' }),
        }),
      )
    })
  })

  it('AccountActivity displays courier tracking and loads payment protection status', async () => {
    const order: SellerOrder = {
      id: 'ord-1',
      order_number: 'PF-2001',
      buyer_id: 'buyer-1',
      seller_id: 'seller-1',
      status: 'shipped',
      payment_status: 'paid',
      payment_method: 'jazzcash',
      fulfilment_method: 'delivery',
      contact_phone: '03001234567',
      shipping_city: 'Lahore',
      shipping_area: 'Gulberg',
      subtotal_paisa: 350000,
      delivery_fee_paisa: 20000,
      total_amount_paisa: 370000,
      courier_code: 'leopards',
      tracking_number: 'LEO-4455',
      tracking_status: 'in_transit',
      created_at: '2026-12-01T10:00:00Z',
      items: [{ id: 'oi-1', product_id: 'prod-1', product_title: 'Kurta', quantity: 1, unit_price_paisa: 350000, total_price_paisa: 350000 }],
    }
    const protection: PaymentProtectionRecord = {
      id: 'pp-1',
      order_id: 'ord-1',
      protection_status: 'held',
      protected_amount_paisa: 370000,
      custody_mode: 'foundation_ledger_only',
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/orders/buyer') return [order]
      if (path === '/disputes/me') return []
      if (path === '/reviews/me') return []
      if (path === '/payment-protection/orders/ord-1') return protection
      return []
    })

    render(
      <MemoryRouter>
        <AccountActivity />
      </MemoryRouter>,
    )

    expect(await screen.findByText(/LEO-4455/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Payment protection' }))
    expect(await screen.findByText(/foundation ledger only/i)).toBeInTheDocument()
  })
})
