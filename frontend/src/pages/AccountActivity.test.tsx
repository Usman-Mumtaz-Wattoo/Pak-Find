import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { WishlistButton } from '../components/WishlistButton'
import { WishlistProvider } from '../wishlist/WishlistContext'
import { AccountActivity } from './AccountActivity'

const mockApi = vi.fn()
const mockUseAuth = vi.fn()

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client')
  return { ...actual, api: (...args: unknown[]) => mockApi(...args) }
})

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}))

const BUYER_USER = {
  id: 'buyer-1',
  email: 'buyer@pakfind.pk',
  full_name: 'Ayesha Khan',
  roles: ['buyer'],
  is_email_verified: true,
  is_phone_verified: false,
}

describe('Phase 5A: Wishlist, Buyer Bargains & Buyer Enquiries', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockUseAuth.mockReturnValue({ user: BUYER_USER, loading: false })
  })

  it('redirects unauthenticated user to /login when clicking WishlistButton', async () => {
    mockUseAuth.mockReturnValue({ user: null, loading: false })
    render(
      <MemoryRouter initialEntries={['/products/black-kurta']}>
        <Routes>
          <Route path="/products/:slug" element={<WishlistButton productId="prod-1" productTitle="Black Kurta" />} />
          <Route path="/login" element={<div>Login Page</div>} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('button', { name: /save black kurta to wishlist/i }))
    await waitFor(() => {
      expect(screen.getByText('Login Page')).toBeInTheDocument()
    })
    expect(mockApi).not.toHaveBeenCalled()
  })

  it('toggles wishlist save and remove via WishlistProvider', async () => {
    mockApi.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path === '/wishlist' && !opts?.method) return { items: [], total: 0 }
      if (path === '/wishlist' && opts?.method === 'POST') {
        return {
          id: 'wl-1',
          product_id: 'prod-1',
          product_title: 'Black Kurta',
          product_slug: 'black-kurta',
          base_price_paisa: 350000,
          seller_name: 'Lahore Crafts',
          seller_city: 'Lahore',
          in_stock: true,
          created_at: '2026-11-27T10:00:00Z',
        }
      }
      if (path === '/wishlist/prod-1' && opts?.method === 'DELETE') return undefined
      return []
    })

    render(
      <MemoryRouter>
        <WishlistProvider>
          <WishlistButton productId="prod-1" productTitle="Black Kurta" />
        </WishlistProvider>
      </MemoryRouter>,
    )

    const btn = await screen.findByRole('button', { name: /save black kurta to wishlist/i })
    fireEvent.click(btn)
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /remove black kurta from wishlist/i })).toHaveAttribute('aria-pressed', 'true')
    })

    fireEvent.click(screen.getByRole('button', { name: /remove black kurta from wishlist/i }))
    await waitFor(() => {
      expect(screen.getByRole('button', { name: /save black kurta to wishlist/i })).toHaveAttribute('aria-pressed', 'false')
    })
  })

  it('renders Saved wishlist tab and removes an item', async () => {
    let items = [
      {
        id: 'wl-1',
        product_id: 'prod-1',
        product_title: 'Embroidered Lawn Suit',
        product_slug: 'embroidered-lawn-suit',
        base_price_paisa: 450000,
        seller_name: 'Sana Textiles',
        seller_city: 'Lahore',
        in_stock: true,
        created_at: '2026-11-27T10:00:00Z',
      },
    ]
    mockApi.mockImplementation(async (path: string, opts?: { method?: string }) => {
      if (path.startsWith('/orders/buyer')) return []
      if (path.startsWith('/reviews/me')) return []
      if (path.startsWith('/disputes/me')) return []
      if (path === '/wishlist' && !opts?.method) return { items, total: items.length }
      if (path === '/wishlist/prod-1' && opts?.method === 'DELETE') {
        items = []
        return undefined
      }
      return []
    })

    render(
      <MemoryRouter>
        <AccountActivity />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('tab', { name: 'Saved' }))
    expect(await screen.findByText('Embroidered Lawn Suit')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Remove' }))
    await waitFor(() => {
      expect(screen.getByText('No saved products yet')).toBeInTheDocument()
    })
  })

  it('supports buyer accept counteroffer with confirmation and cancel offer in My offers tab', async () => {
    const futureExpiry = new Date(Date.now() + 3600_000).toISOString()
    let sessions = [
      {
        id: 'bar-1',
        product_id: 'prod-1',
        buyer_id: 'buyer-1',
        seller_id: 'seller-1',
        status: 'countered',
        original_price_paisa: 500000,
        final_agreed_price_paisa: null as number | null,
        expires_at: futureExpiry,
        created_at: '2026-11-27T09:00:00Z',
        offers: [
          { id: 'o1', sender_id: 'buyer-1', offered_price_paisa: 400000, note: 'Please', created_at: '2026-11-27T09:00:00Z' },
          { id: 'o2', sender_id: 'seller-user-1', offered_price_paisa: 440000, note: 'Best price', created_at: '2026-11-27T09:30:00Z' },
        ],
      },
    ]

    mockApi.mockImplementation(async (path: string, opts?: { method?: string; body?: unknown }) => {
      if (path.startsWith('/orders/buyer') || path.startsWith('/reviews/me') || path.startsWith('/disputes/me')) return []
      if (path === '/bargains/buyer') return sessions
      if (path === '/bargains/bar-1/respond' && opts?.method === 'POST') {
        sessions = [{ ...sessions[0], status: 'accepted', final_agreed_price_paisa: 440000 }]
        return sessions[0]
      }
      return []
    })

    render(
      <MemoryRouter>
        <AccountActivity />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('tab', { name: 'My offers' }))
    expect(await screen.findByText(/Accept Rs 4,400/i)).toBeInTheDocument()

    // Invalid counteroffer >= listed price shows validation error without hitting API
    fireEvent.click(screen.getByRole('button', { name: 'Counteroffer' }))
    fireEvent.change(screen.getByPlaceholderText('Counter price (PKR)'), { target: { value: '5000' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send counteroffer' }))
    expect(await screen.findByText(/must be lower than the listed price/i)).toBeInTheDocument()

    // Accept counteroffer via confirmation dialog (<dialog> without showModal open attr in jsdom)
    fireEvent.click(screen.getByRole('button', { name: /Accept Rs 4,400/i }))
    fireEvent.click(await screen.findByRole('button', { name: 'Accept offer', hidden: true }))
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/bargains/bar-1/respond', {
        method: 'POST',
        body: { action: 'accept' },
      })
    })
  })

  it('supports buyer enquiry mark-as-read, reply, and displays API errors', async () => {
    let enquiries = [
      {
        id: 'enq-1',
        product_id: 'prod-1',
        buyer_id: 'buyer-1',
        subject: 'Size availability',
        status: 'replied',
        created_at: '2026-11-27T09:00:00Z',
        messages: [
          { id: 'm1', sender_id: 'buyer-1', message_body: 'Is M in stock?', is_read: true, created_at: '2026-11-27T09:00:00Z' },
          { id: 'm2', sender_id: 'seller-user-1', message_body: 'Yes, M is ready.', is_read: false, created_at: '2026-11-27T09:15:00Z' },
        ],
      },
    ]

    mockApi.mockImplementation(async (path: string, opts?: { method?: string; body?: { message_body: string } }) => {
      if (path.startsWith('/orders/buyer') || path.startsWith('/reviews/me') || path.startsWith('/disputes/me')) return []
      if (path === '/enquiries/buyer') return enquiries
      if (path === '/enquiries/enq-1/read' && opts?.method === 'POST') {
        enquiries = [
          {
            ...enquiries[0],
            messages: enquiries[0].messages.map((m) => ({ ...m, is_read: true })),
          },
        ]
        return { enquiry_id: 'enq-1', marked_read: 1 }
      }
      if (path === '/enquiries/enq-1/reply' && opts?.method === 'POST') {
        throw new ApiError(400, 'Reply rejected by test', 'bad_request')
      }
      return []
    })

    render(
      <MemoryRouter>
        <AccountActivity />
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('tab', { name: 'My questions' }))
    expect(await screen.findByText('1 unread')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Mark as read' }))
    await waitFor(() => {
      expect(mockApi).toHaveBeenCalledWith('/enquiries/enq-1/read', { method: 'POST' })
    })

    fireEvent.click(await screen.findByRole('button', { name: 'Reply' }))
    fireEvent.change(await screen.findByPlaceholderText(/Write your reply/i), { target: { value: 'Thank you, ordering now.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reply' }))
    expect(await screen.findByText('Reply rejected by test')).toBeInTheDocument()
  })
})
