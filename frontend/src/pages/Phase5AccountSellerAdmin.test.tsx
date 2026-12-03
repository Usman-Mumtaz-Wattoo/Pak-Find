import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { BrandsPage } from '../admin/CataloguePages'
import { Header } from '../components/Layout'
import { EarningsPage } from '../seller/Earnings'
import SellerOverview from '../seller/Overview'
import type {
  AppNotification,
  CommissionLedger,
  CommissionPayment,
  CommissionStatement,
  Order as SellerOrder,
} from '../seller/types'
import Account from './Account'
import { AccountActivity } from './AccountActivity'
import ProductDetail from './ProductDetail'
import type { Brand, Product, SellerDashboardMetrics } from '../api/types'

const mockApi = vi.fn()
const mockUseAuth = vi.fn()
const mockSetUser = vi.fn()

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client')
  return { ...actual, api: (...args: unknown[]) => mockApi(...args) }
})

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}))

vi.mock('../theme/ThemeContext', () => ({
  useTheme: () => ({ theme: 'light', toggle: vi.fn() }),
  ThemeToggle: () => <button type="button">Theme</button>,
}))

vi.mock('../seller/SellerLayout', () => ({
  useSeller: () => ({
    profile: { id: 'seller-1', business_name: 'Lahore Crafts', verification_status: 'verified', documents: [], delivery_zones: [] },
    reload: vi.fn(),
  }),
}))

vi.mock('../cart/CartContext', () => ({
  useCart: () => ({
    cart: null,
    count: 0,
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

describe('Phase 5D: Account, Notifications, Disputes, Reviews, Seller & Admin', () => {
  beforeEach(() => {
    mockApi.mockReset()
    mockUseAuth.mockReset()
    mockSetUser.mockReset()
    mockUseAuth.mockReturnValue({
      user: {
        id: 'buyer-1',
        email: 'buyer@pakfind.pk',
        full_name: 'Amina Khan',
        roles: ['buyer'],
        is_email_verified: true,
        is_phone_verified: true,
        created_at: '2026-01-01T00:00:00Z',
      },
      loading: false,
      setUser: mockSetUser,
      logout: vi.fn(),
    })
  })

  it('Header renders unread notification badge from GET /notifications/unread-count', async () => {
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/notifications/unread-count') return { unread_count: 4 }
      return null
    })

    render(
      <MemoryRouter>
        <Header />
      </MemoryRouter>,
    )

    expect(await screen.findByTestId('nav-unread-count')).toHaveTextContent('4')
  })

  it('AccountActivity supports notification offset pagination, mark-one read, buyer dispute reply, and review edit', async () => {
    const firstBatch: AppNotification[] = Array.from({ length: 20 }, (_, i) => ({
      id: `n-${i + 1}`,
      notification_type: 'order',
      title: `Notif ${i + 1}`,
      message: `Detail ${i + 1}`,
      is_read: i > 0,
      created_at: '2026-12-01T10:00:00Z',
    }))
    const secondBatch: AppNotification[] = [
      { id: 'n-21', notification_type: 'order', title: 'Notif 21', message: 'Page 2 item', is_read: false, created_at: '2026-12-01T11:00:00Z' },
    ]
    const order: SellerOrder = {
      id: 'ord-1',
      order_number: 'PF-1001',
      buyer_id: 'buyer-1',
      seller_id: 'seller-1',
      status: 'delivered',
      payment_status: 'paid',
      payment_method: 'cod',
      fulfilment_method: 'delivery',
      contact_phone: '03001112233',
      subtotal_paisa: 350000,
      delivery_fee_paisa: 20000,
      total_amount_paisa: 370000,
      shipping_city: 'Lahore',
      shipping_area: 'Gulberg',
      shipping_address: 'Street 1',
      created_at: '2026-12-01T08:00:00Z',
      items: [{ id: 'oi-1', product_id: 'prod-1', product_title: 'Black Kurta', quantity: 1, unit_price_paisa: 350000, total_price_paisa: 350000 }],
    }
    const dispute = {
      id: 'disp-1',
      order_id: 'ord-1',
      buyer_id: 'buyer-1',
      seller_id: 'seller-1',
      reason: 'damaged',
      status: 'open',
      description: 'Box crushed',
      created_at: '2026-12-01T09:00:00Z',
      messages: [{ id: 'dm-1', sender_id: 'seller-1', message_body: 'Please share a photo.', created_at: '2026-12-01T09:05:00Z' }],
    }
    const review = {
      id: 'rev-1',
      product_id: 'prod-1',
      order_item_id: 'oi-1',
      rating: 4,
      body: 'Nice fabric',
      status: 'published',
      verified_purchase: true,
      created_at: '2026-12-01T09:30:00Z',
    }

    mockApi.mockImplementation(async (path: string, opts?: { query?: { offset?: number } }) => {
      if (path === '/orders/buyer') return [order]
      if (path === '/disputes/me') return [dispute]
      if (path === '/reviews/me') return [review]
      if (path === '/notifications') return opts?.query?.offset === 20 ? secondBatch : firstBatch
      if (path === '/notifications/n-1/read') return { ...firstBatch[0], is_read: true }
      if (path === '/disputes/disp-1/messages') return { id: 'dm-2' }
      if (path === '/reviews/rev-1') return { ...review, rating: 5, body: 'Updated great fabric' }
      return []
    })

    render(
      <MemoryRouter initialEntries={['/account?tab=notifications']}>
        <AccountActivity />
      </MemoryRouter>,
    )

    // Notifications: pagination + mark-one read
    fireEvent.click(screen.getByRole('tab', { name: 'Notifications' }))
    expect(await screen.findByText('Notif 1')).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: 'Mark read' })[0])
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/notifications/n-1/read', { method: 'PATCH' })
    })

    fireEvent.click(screen.getByRole('button', { name: 'Load more' }))
    expect(await screen.findByText('Notif 21')).toBeInTheDocument()

    // Orders: dispute reply + review edit
    fireEvent.click(screen.getByRole('tab', { name: 'My orders' }))
    expect(await screen.findByText('Please share a photo.')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Reply to dispute'), { target: { value: 'Uploaded photo via chat.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send message' }))
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/disputes/disp-1/messages', {
        method: 'POST',
        body: { message_body: 'Uploaded photo via chat.' },
      })
    })

    fireEvent.click(screen.getByRole('button', { name: 'Edit review' }))
    fireEvent.change(screen.getByLabelText('Your review (optional)'), { target: { value: 'Updated great fabric' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save review', hidden: true }))
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/reviews/rev-1', {
        method: 'PATCH',
        body: { rating: 4, body: 'Updated great fabric' },
      })
    })
  })

  it('ProductDetail submits review report via POST /reviews/{id}/reports', async () => {
    const product: Product = {
      id: 'prod-1',
      slug: 'cotton-kurta',
      title: 'Black Cotton Kurta',
      description: 'Soft cotton',
      category_id: 'cat-1',
      base_price_paisa: 350000,
      has_variants: false,
      bargaining_enabled: false,
      rating_average: 5,
      rating_count: 1,
      images: [],
      variants: [{ id: 'v1', sku: 'CK1', title: 'Default', price_paisa: 350000, stock_quantity: 5, is_active: true }],
    }
    const reviews = [
      { id: 'rev-9', product_id: 'prod-1', rating: 1, body: 'Call 03001234567', status: 'published', verified_purchase: false, created_at: '2026-12-01T10:00:00Z' },
    ]
    mockApi.mockImplementation(async (path: string) => {
      if (path.startsWith('/products/public/')) return product
      if (path === '/reviews/product/prod-1') return reviews
      if (path === '/categories') return []
      if (path === '/reviews/rev-9/reports') return { id: 'rep-1' }
      return null
    })

    render(
      <MemoryRouter initialEntries={['/products/cotton-kurta']}>
        <Routes>
          <Route path="/products/:slug" element={<ProductDetail />} />
        </Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByText('Call 03001234567')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Report review' }))
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'contact_details' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send report', hidden: true }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/reviews/rev-9/reports', {
        method: 'POST',
        body: { reason: 'contact_details', details: null },
      })
    })
  })

  it('Account validates and submits signed-in password change to POST /auth/change-password', async () => {
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/auth/change-password') return { id: 'buyer-1', email: 'buyer@pakfind.pk', full_name: 'Amina Khan', roles: ['buyer'] }
      return []
    })

    render(
      <MemoryRouter initialEntries={['/account']}>
        <Account />
      </MemoryRouter>,
    )

    fireEvent.change(screen.getByLabelText('Current password'), { target: { value: 'OldPass123!' } })
    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'NewPass123!' } })
    fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: 'Mismatch1!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Change password' }))
    expect(await screen.findByText('The new passwords do not match.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Confirm new password'), { target: { value: 'NewPass123!' } })
    fireEvent.click(screen.getByRole('button', { name: 'Change password' }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/auth/change-password', {
        method: 'POST',
        body: { current_password: 'OldPass123!', new_password: 'NewPass123!' },
      })
      expect(mockSetUser).toHaveBeenCalled()
    })
    expect(await screen.findByText(/Password changed/)).toBeInTheDocument()
  })

  it('Seller Earnings uploads commission receipt attachment and SellerOverview loads GET /sellers/me/dashboard', async () => {
    mockUseAuth.mockReturnValue({ user: { id: 'seller-1', full_name: 'Tariq Mahmood', roles: ['seller'] }, loading: false })
    const ledger: CommissionLedger = {
      outstanding_paisa: 50000,
      awaiting_verification_paisa: 25000,
      on_hold_paisa: 0,
      available_credit_paisa: 0,
      entries: [],
    }
    const statement: CommissionStatement = {
      period_start: '2026-11-01T00:00:00Z',
      period_end: '2026-12-01T00:00:00Z',
      accrued_in_period_paisa: 50000,
      verified_payments_in_period_paisa: 0,
      outstanding_at_period_end_paisa: 50000,
      accrued_lines: [],
      outstanding_lines: [],
    }
    const payment: CommissionPayment = {
      id: 'pay-1',
      amount_paisa: 25000,
      payment_method: 'bank_transfer',
      reference: 'TXN-88',
      paid_on: '2026-12-01',
      status: 'submitted',
      attachments: [],
    }
    const metrics: SellerDashboardMetrics = {
      seller_id: 'seller-1',
      business_name: 'Lahore Crafts',
      verification_status: 'verified',
      generated_at: '2026-12-01T12:00:00Z',
      products_total: 12,
      products_active: 10,
      products_out_of_stock: 2,
      orders_total: 24,
      orders_by_status: { pending_payment: 4, delivered: 20 },
      revenue_delivered_paisa: 800000,
      cod_collected_paisa: 800000,
      open_enquiries_count: 3,
      active_bargains_count: 2,
      open_disputes_count: 0,
    }

    mockApi.mockImplementation(async (path: string) => {
      if (path === '/settlements/me') {
        return { total_earned_paisa: 750000, pending_balance_paisa: 0, eligible_for_payout_paisa: 0, settled_balance_paisa: 750000, total_commission_paid_paisa: 50000 }
      }
      if (path === '/settlements/commission/ledger') return ledger
      if (path === '/settlements/commission/statement') return statement
      if (path === '/settlements/commission/payments') return [payment]
      if (path === '/settlements/commission/payments/pay-1/attachments') return { id: 'att-1' }
      if (path === '/sellers/me/dashboard') return metrics
      if (path === '/products/me/inventory-review') return []
      if (path === '/orders/seller') return []
      return null
    })

    const { unmount } = render(
      <MemoryRouter>
        <EarningsPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText(/TXN-88/)).toBeInTheDocument()
    const fileInput = screen.getByLabelText('Attach receipt (JPEG, PNG, PDF)')
    const badFile = new File(['bad'], 'bad.txt', { type: 'text/plain' })
    fireEvent.change(fileInput, { target: { files: [badFile] } })
    expect(await screen.findByText('Upload a JPEG, PNG, or PDF receipt.')).toBeInTheDocument()

    const pdfFile = new File(['%PDF-1.4'], 'receipt.pdf', { type: 'application/pdf' })
    fireEvent.change(fileInput, { target: { files: [pdfFile] } })
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith(
        '/settlements/commission/payments/pay-1/attachments',
        expect.objectContaining({ method: 'POST', form: expect.any(FormData) }),
      )
    })
    unmount()

    render(
      <MemoryRouter>
        <SellerOverview />
      </MemoryRouter>,
    )
    expect(await screen.findByText('24 total orders')).toBeInTheDocument()
    expect(mockApi).toHaveBeenCalledWith('/sellers/me/dashboard', expect.any(Object))
  })

  it('Admin BrandsPage verifies brand via PATCH /admin/brands/{id}/verify', async () => {
    mockUseAuth.mockReturnValue({ user: { id: 'admin-1', roles: ['admin'] }, loading: false })
    const brand: Brand = {
      id: 'brand-1',
      name: 'Sapphire',
      slug: 'sapphire',
      official_domain: 'sapphireonline.pk',
      is_verified: false,
      is_active: true,
    }
    mockApi.mockImplementation(async (path: string) => {
      if (path === '/admin/brands') return [brand]
      if (path === '/admin/brand-listings') return []
      if (path === '/admin/categories') return []
      if (path === '/admin/brands/brand-1/verify') return { ...brand, is_verified: true }
      return null
    })

    render(
      <MemoryRouter>
        <BrandsPage />
      </MemoryRouter>,
    )

    expect(await screen.findByText('Sapphire')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Verify' }))
    fireEvent.change(screen.getByLabelText(/Reason/), { target: { value: 'Verified official domain' } })
    fireEvent.click(screen.getByRole('button', { name: 'Verify brand', hidden: true }))

    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/admin/brands/brand-1/verify', {
        method: 'PATCH',
        body: {
          is_verified: true,
          official_domain: 'sapphireonline.pk',
          reason: 'Verified official domain',
        },
      })
    })
  })
})
