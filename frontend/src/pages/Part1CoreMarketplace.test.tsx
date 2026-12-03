import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { BuyBox } from '../components/BuyBox'
import { CompareProvider } from '../compare/CompareContext'
import { ProductFormPage } from '../seller/ProductPages'
import { AccountActivity } from './AccountActivity'
import Discover from './Discover'
import ProductDetail from './ProductDetail'
import { CheckoutPage } from './Shop'
import type { Product, RecentSearch, RecentlyViewedItem, SavedAddress } from '../api/types'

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

describe('Part 1 Frontend Integrations: Addresses, Recent Searches, Recently Viewed & Auto-Bargain', () => {
  beforeEach(() => {
    mockApi.mockReset()
    mockApi.mockResolvedValue(null)
    mockUseAuth.mockReset()
    mockUseAuth.mockReturnValue({
      user: {
        id: 'buyer-1',
        email: 'buyer@pakfind.pk',
        full_name: 'Amina Khan',
        phone_number: '+923001234567',
        roles: ['buyer'],
        is_email_verified: true,
        is_phone_verified: true,
      },
      loading: false,
    })
  })

  it('AccountActivity Addresses & Recently Viewed tabs call /addresses and /products/recently-viewed', async () => {
    const addresses: SavedAddress[] = [
      {
        id: 'addr-1',
        user_id: 'buyer-1',
        label: 'Home',
        recipient_name: 'Amina Khan',
        phone_number: '03001234567',
        city: 'Lahore',
        area: 'Gulberg',
        address_line: 'House 12, Street 4',
        is_default: true,
      },
    ]
    const viewed: RecentlyViewedItem[] = [
      {
        id: 'rv-1',
        product_id: 'prod-1',
        product_title: 'Black Cotton Kurta',
        product_slug: 'black-cotton-kurta',
        base_price_paisa: 350000,
        in_stock: true,
        viewed_at: '2026-12-01T12:00:00Z',
      },
    ]

    mockApi.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === '/orders/buyer') return []
      if (path === '/disputes/me') return []
      if (path === '/reviews/me') return []
      if (path === '/addresses' && !opts?.method) return addresses
      if (path === '/addresses' && opts?.method === 'POST') return { ...addresses[0], id: 'addr-2', label: 'Office' }
      if (path === '/products/recently-viewed' && !opts?.method) return viewed
      if (path === '/products/recently-viewed' && opts?.method === 'DELETE') return null
      return []
    })

    render(
      <MemoryRouter>
        <AccountActivity />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('tab', { name: 'Addresses' }))
    expect(await screen.findByText(/House 12, Street 4/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: '+ Add delivery address' }))
    fireEvent.change(screen.getByLabelText('Recipient name'), { target: { value: 'Zainab' } })
    fireEvent.change(screen.getByLabelText('Mobile number'), { target: { value: '03211234567' } })
    fireEvent.change(screen.getByLabelText('City'), { target: { value: 'Karachi' } })
    fireEvent.change(screen.getByLabelText('Area'), { target: { value: 'Clifton' } })
    fireEvent.change(screen.getByLabelText('Full address'), { target: { value: 'Flat 5, Block 2' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add address', hidden: true }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith(
        '/addresses',
        expect.objectContaining({
          method: 'POST',
          body: expect.objectContaining({ label: 'Home', city: 'Karachi', area: 'Clifton' }),
        }),
      )
    })

    fireEvent.click(screen.getByRole('tab', { name: 'Recently viewed' }))
    expect(await screen.findByRole('heading', { name: 'Black Cotton Kurta' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Clear history' }))
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/products/recently-viewed', { method: 'DELETE' })
    })
  })

  it('Discover renders recent searches for signed-in users and supports deleting an entry', async () => {
    const recents: RecentSearch[] = [
      { id: 'rs-1', query_text: 'black kurta', city: 'Lahore', result_count: 4, searched_at: '2026-12-01T12:00:00Z' },
    ]
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/categories') return []
      if (path === '/search/cities') return ['Lahore']
      if (path === '/search/recent') return recents
      if (path === '/search/products') {
        return { items: [], total: 0, page: 1, page_size: 24, total_pages: 0, available_brands: [], available_cities: [] }
      }
      return null
    })

    render(
      <MemoryRouter initialEntries={['/products']}>
        <CompareProvider>
          <Discover />
        </CompareProvider>
      </MemoryRouter>,
    )

    expect(await screen.findByRole('button', { name: 'black kurta' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Remove recent search black kurta' }))
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/search/recent/rs-1', { method: 'DELETE' })
    })
  })

  it('ProductDetail records product view and CheckoutPage auto-fills default saved address', async () => {
    const product: Product = {
      id: 'prod-1',
      slug: 'cotton-kurta',
      title: 'Black Cotton Kurta',
      description: 'Soft cotton',
      category_id: 'cat-1',
      base_price_paisa: 350000,
      has_variants: false,
      bargaining_enabled: true,
      images: [],
      variants: [{ id: 'var-1', sku: 'CK1', title: 'Default', price_paisa: 350000, stock_quantity: 5, is_active: true }],
    }
    const savedAddr: SavedAddress = {
      id: 'addr-1',
      user_id: 'buyer-1',
      label: 'Home',
      recipient_name: 'Amina Khan',
      phone_number: '03001234567',
      city: 'Lahore',
      area: 'Gulberg',
      address_line: 'House 12, Street 4',
      is_default: true,
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path.startsWith('/products/public/')) return product
      if (path === '/reviews/product/prod-1') return []
      if (path === '/categories') return []
      if (path === '/addresses') return [savedAddr]
      if (path === '/sellers/lahore-crafts') {
        return {
          id: 'seller-1',
          business_name: 'Lahore Crafts',
          slug: 'lahore-crafts',
          pickup_enabled: false,
          delivery_zones: [{ city: 'Lahore', area_name: 'Gulberg', delivery_fee_paisa: 20000, estimated_delivery_days: 2, is_pickup_available: false }],
        }
      }
      return null
    })

    const { unmount } = render(
      <MemoryRouter initialEntries={['/products/cotton-kurta']}>
        <Routes>
          <Route path="/products/:slug" element={<ProductDetail />} />
        </Routes>
      </MemoryRouter>,
    )
    expect(await screen.findByRole('heading', { name: 'Black Cotton Kurta' })).toBeInTheDocument()
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/products/prod-1/view', { method: 'POST' })
    })
    unmount()

    render(
      <MemoryRouter>
        <CheckoutPage />
      </MemoryRouter>,
    )
    expect(await screen.findByRole('button', { name: /Home \(Gulberg, Lahore\)/ })).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByLabelText('Full address')).toHaveValue('House 12, Street 4')
    })
  })

  it('ProductFormPage submits auto_bargain_allowance_paisa and BuyBox shows auto-approved offer toast', async () => {
    mockUseAuth.mockReturnValue({ user: { id: 'seller-1', roles: ['seller'] }, loading: false })
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/categories') return [{ id: 'cat-1', name: 'Fashion', slug: 'fashion', is_active: true, parent_id: null }]
      if (path === '/brands') return []
      if (path === '/products') return { id: 'p-new' }
      if (path === '/bargains') return { id: 'b-1', status: 'accepted', final_agreed_price_paisa: 68500 }
      return null
    })

    const { unmount } = render(
      <MemoryRouter initialEntries={['/seller/products/new']}>
        <Routes>
          <Route path="/seller/products/new" element={<ProductFormPage />} />
          <Route path="/seller/products" element={<div>Saved</div>} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { name: 'Add a product' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Product name'), { target: { value: 'Lawn Kurta' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Summer kurta' } })
    fireEvent.change(screen.getByLabelText('Category'), { target: { value: 'cat-1' } })
    fireEvent.change(screen.getByLabelText('Price (Rs)'), { target: { value: '700' } })
    fireEvent.change(screen.getByLabelText(/Auto-approve discount up to/), { target: { value: '15' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add product' }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith(
        '/products',
        expect.objectContaining({
          method: 'POST',
          body: expect.objectContaining({ auto_bargain_allowance_paisa: 1500 }),
        }),
      )
    })
    unmount()

    const product: Product = {
      id: 'prod-1',
      slug: 'lawn-kurta',
      title: 'Lawn Kurta',
      description: 'Summer kurta',
      category_id: 'cat-1',
      base_price_paisa: 70000,
      has_variants: false,
      bargaining_enabled: true,
      images: [],
      variants: [{ id: 'var-1', sku: 'LK1', title: 'Standard', price_paisa: 70000, stock_quantity: 5, is_active: true }],
    }
    render(
      <MemoryRouter>
        <BuyBox product={product} />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Make an offer' }))
    fireEvent.change(screen.getByRole('textbox', { name: /Your price per unit/, hidden: true }), { target: { value: '685' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send offer', hidden: true }))

    expect(await screen.findByText(/Offer automatically accepted!/)).toBeInTheDocument()
  })
})
