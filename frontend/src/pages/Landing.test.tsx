import { act, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Landing from './Landing'

const mockApi = vi.fn()
const mockUseAuth = vi.fn()

vi.mock('../api/client', async () => {
  const actual = await vi.importActual<typeof import('../api/client')>('../api/client')
  return {
    ...actual,
    api: (...args: unknown[]) => mockApi(...args),
  }
})

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}))

vi.mock('../cart/CartContext', () => ({
  useCart: () => ({ add: vi.fn(), count: 0 }),
}))

vi.mock('../wishlist/WishlistContext', () => ({
  useWishlist: () => ({ ids: new Set<string>(), toggle: vi.fn(), isSaved: () => false }),
  useWishlistOptional: () => ({ ids: new Set<string>(), toggle: vi.fn(), isSaved: () => false }),
}))

vi.mock('../compare/CompareContext', () => ({
  useCompareOptional: () => ({
    items: [],
    maxItems: 4,
    isSelected: () => false,
    toggle: vi.fn(),
    remove: vi.fn(),
    clear: vi.fn(),
  }),
}))

function LocationEcho() {
  const loc = useLocation()
  return (
    <div data-testid="route-echo">
      {loc.pathname}
      {loc.search}
    </div>
  )
}

function setupDefaultMocks() {
  mockApi.mockImplementation((path: string) => {
    if (path === '/search/cities') return Promise.resolve(['Lahore', 'Karachi'])
    if (path === '/categories') {
      return Promise.resolve([
        { id: 'c1', name: 'Fashion', slug: 'fashion', parent_id: null, is_active: true },
        { id: 'c2', name: 'Electronics', slug: 'electronics', parent_id: null, is_active: true },
      ])
    }
    if (path === '/search/products') {
      return Promise.resolve({
        items: [
          {
            id: 'p1',
            slug: 'cotton-kurta',
            title: 'Embroidered Cotton Kurta',
            base_price_paisa: 420000,
            category_name: 'Fashion',
            seller_name: 'Lahore Loom',
            seller_city: 'Lahore',
            seller_area: 'Gulberg',
            seller_verification_status: 'verified',
            seller_slug: 'lahore-loom',
            in_stock: true,
            availability_status: 'recently_confirmed',
          },
        ],
        total: 1,
        page: 1,
        page_size: 4,
      })
    }
    if (path === '/sellers') {
      return Promise.resolve([
        {
          business_name: 'Lahore Loom',
          slug: 'lahore-loom',
          city: 'Lahore',
          primary_area: 'Gulberg III',
          pickup_enabled: true,
        },
      ])
    }
    if (path === '/brands') {
      return Promise.resolve([
        {
          id: 'b1',
          name: 'Indus Heritage',
          slug: 'indus-heritage',
          official_domain: 'indusheritage.pk',
          is_verified: true,
          is_active: true,
        },
      ])
    }
    if (path === '/products/recently-viewed') {
      return Promise.resolve([
        {
          id: 'rv1',
          product_id: 'p2',
          product_title: 'Brass Table Lamp',
          product_slug: 'brass-table-lamp',
          base_price_paisa: 650000,
          in_stock: true,
          viewed_at: '2026-12-01T10:00:00Z',
        },
      ])
    }
    return Promise.resolve([])
  })
}

describe('Homepage (Landing): showcase carousel, unified search and real data sections', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    mockUseAuth.mockReturnValue({ user: null })
    setupDefaultMocks()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('autoplays the showcase every 6.5 seconds, supports manual navigation and pause', () => {
    vi.useFakeTimers()
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>,
    )
    const carousel = screen.getByRole('region', { name: 'What you can find on PakFind' })
    const activeTitle = () => carousel.querySelector('.showcase__title')?.textContent
    expect(activeTitle()).toBe('Festive wear from Pakistan’s ateliers')

    act(() => {
      vi.advanceTimersByTime(6500)
    })
    expect(activeTitle()).toBe('Phones, audio and everyday tech')

    fireEvent.click(screen.getByRole('button', { name: 'Previous slide' }))
    expect(activeTitle()).toBe('Festive wear from Pakistan’s ateliers')

    fireEvent.click(screen.getByRole('button', { name: /Show slide 3/ }))
    expect(activeTitle()).toBe('Independent shops, handmade goods')

    fireEvent.click(screen.getByRole('button', { name: 'Pause slideshow' }))
    act(() => {
      vi.advanceTimersByTime(20000)
    })
    expect(activeTitle()).toBe('Independent shops, handmade goods')
    expect(screen.getByRole('button', { name: 'Play slideshow' })).toBeInTheDocument()
  })

  it('renders hero copy, actions, database categories, the advisor banner and expandable steps (no FAQ)', async () => {
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { level: 1, name: /Everything You Want\. Every Seller Worth Finding\./i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Explore Products/i })).toHaveAttribute('href', '/products')
    expect(screen.getByRole('link', { name: /How It Works/i })).toHaveAttribute('href', '#how-it-works')
    expect(screen.getByText('Discover local sellers, compare delivered prices, bargain with sellers, shop with clarity.')).toBeInTheDocument()

    expect(await screen.findByRole('link', { name: /Fashion/ })).toHaveAttribute('href', '/products?category=fashion')
    expect(screen.getByRole('heading', { name: /Find Your Next Favourite/ })).toBeInTheDocument()
    expect(screen.getByText('Explore the things you love, all in one place.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /^Explore All/i })).toHaveAttribute('href', '/categories')
    expect(screen.getByRole('heading', { name: /Shopping, Without the Guesswork\./ })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /Your Next Great Find Starts With a Conversation\./ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Find a wedding outfit under PKR 15,000/ })).toHaveAttribute('href', '/advisor?q=' + encodeURIComponent('Find a wedding outfit under PKR 15,000'))
    expect(screen.getByRole('link', { name: /Open the Advisor/i })).toHaveAttribute('href', '/advisor')
    expect(screen.getByRole('heading', { name: /From Discovery to Doorstep\./ })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /Your Store Deserves to Be Discovered\./ })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Start Selling With PakFind/ })).toHaveAttribute('href', '/sell/register')
    expect(screen.queryByText(/Frequently asked questions/i)).not.toBeInTheDocument()

    const toggle = screen.getByRole('button', { name: /Show details/i })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText(/Search understands English and Roman Urdu/)).toBeVisible()
  })

  it('shows server history for signed-in buyers and browser history for guests, and hides the section when empty', async () => {
    const { unmount } = render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>,
    )
    expect(screen.queryByRole('heading', { name: /Pick Up Where You Left Off/ })).not.toBeInTheDocument()
    unmount()

    localStorage.setItem(
      'pakfind.recentlyViewed',
      JSON.stringify([{ id: 'local-p3', product_id: 'p3', product_slug: 'clay-pot', product_title: 'Clay Pot', base_price_paisa: 120000, in_stock: true, viewed_at: '2026-12-01T10:00:00Z' }]),
    )
    const guest = render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>,
    )
    expect(await screen.findByText('Clay Pot')).toBeInTheDocument()
    guest.unmount()

    mockUseAuth.mockReturnValue({ user: { id: 'u1', email: 'buyer@pakfind.pk', roles: ['buyer'] } })
    render(
      <MemoryRouter>
        <Landing />
      </MemoryRouter>,
    )
    expect(await screen.findByText('Brass Table Lamp')).toBeInTheDocument()
  })

  it('switches between Text, Image and URL search modes and validates URL input', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/products" element={<LocationEcho />} />
        </Routes>
      </MemoryRouter>,
    )

    fireEvent.click(screen.getByRole('tab', { name: /Image/i }))
    expect(screen.getByRole('button', { name: /Upload a photo/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Search by photo/i }))
    expect(screen.getByRole('alert')).toHaveTextContent(/Choose or drop a product photo/i)

    fireEvent.click(screen.getByRole('tab', { name: /Product link/i }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Product link' }), { target: { value: 'invalid-url' } })
    fireEvent.click(screen.getByRole('button', { name: /Find matches/i }))
    expect(screen.getByRole('alert')).toHaveTextContent(/does not look like a web address/i)

    fireEvent.change(screen.getByRole('textbox', { name: 'Product link' }), { target: { value: 'https://shop.pk/item/kurta' } })
    fireEvent.click(screen.getByRole('button', { name: /Find matches/i }))
    expect(screen.getByTestId('route-echo')).toHaveTextContent('/products?mode=url&url=https%3A%2F%2Fshop.pk%2Fitem%2Fkurta')
  })

  it('text search goes to the shop with the query', () => {
    render(
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/products" element={<LocationEcho />} />
        </Routes>
      </MemoryRouter>,
    )
    fireEvent.change(screen.getByRole('combobox', { name: 'Search products' }), { target: { value: 'black kurta' } })
    fireEvent.click(screen.getByRole('button', { name: /^Search$/ }))
    expect(screen.getByTestId('route-echo')).toHaveTextContent('/products?query=black%20kurta')
  })
})
