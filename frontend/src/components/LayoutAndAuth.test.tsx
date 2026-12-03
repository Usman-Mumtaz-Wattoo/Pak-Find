import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { Footer, Header } from './Layout'
import Login from '../pages/auth/Login'
import { ThemeProvider } from '../theme/ThemeContext'

const mockUseAuth = vi.fn()
const mockLogin = vi.fn()

vi.mock('../auth/AuthContext', () => ({
  useAuth: () => mockUseAuth(),
}))

vi.mock('../cart/CartContext', () => ({
  useCart: () => ({ count: 2 }),
}))

describe('Navbar, Footer, Theme Toggle, and Login', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    document.documentElement.dataset.theme = 'light'
    mockUseAuth.mockReturnValue({
      user: null,
      logout: vi.fn(),
      login: mockLogin,
    })
  })

  it('main navigation is Home, Categories, Reels, Advisor, About; search icon opens the shop', () => {
    render(
      <ThemeProvider>
        <MemoryRouter>
          <Header />
        </MemoryRouter>
      </ThemeProvider>,
    )
    const nav = screen.getByRole('navigation', { name: 'Main' })
    const labels = Array.from(nav.querySelectorAll('a')).map((a) => a.textContent)
    expect(labels).toEqual(['Home', 'Categories', 'Reels', 'Advisor', 'About'])
    expect(screen.getByRole('link', { name: 'Search products' })).toHaveAttribute('href', '/products')
  })

  it('renders guest navigation, theme toggle, and cart count in Header', () => {
    render(
      <ThemeProvider>
        <MemoryRouter>
          <Header />
        </MemoryRouter>
      </ThemeProvider>,
    )
    expect(screen.getByRole('link', { name: 'Log in' })).toHaveAttribute('href', '/login')
    expect(screen.getByRole('link', { name: 'Sign up' })).toHaveAttribute('href', '/register')
    expect(screen.getByTestId('cart-link')).toHaveTextContent('2')

    const toggle = screen.getByTestId('theme-toggle')
    fireEvent.click(toggle)
    expect(document.documentElement.dataset.theme).toBe('dark')
  })

  it('renders role-appropriate links for seller and admin', () => {
    mockUseAuth.mockReturnValue({
      user: { id: 'u1', roles: ['seller', 'admin'] },
      logout: vi.fn(),
      login: mockLogin,
    })
    render(
      <ThemeProvider>
        <MemoryRouter>
          <Header />
        </MemoryRouter>
      </ThemeProvider>,
    )
    expect(screen.getByRole('link', { name: 'Seller dashboard' })).toHaveAttribute('href', '/seller')
    expect(screen.getByRole('link', { name: 'Admin dashboard' })).toHaveAttribute('href', '/admin')
    expect(screen.getByRole('link', { name: 'My account' })).toHaveAttribute('href', '/account')
  })

  it('renders all PakFind Footer links', () => {
    render(
      <MemoryRouter>
        <Footer />
      </MemoryRouter>,
    )
    for (const [name, href] of [
      ['Home', '/'],
      ['Reels', '/reels'],
      ['Shopping Advisor', '/advisor'],
      ['Register your business', '/sell/register'],
      ['About PakFind', '/about'],
      ['How it works', '/how-it-works'],
      ['FAQ', '/faq'],
      ['Contact', '/contact'],
      ['Categories', '/categories'],
      ['Shop & search', '/products'],
      ['Sell on PakFind', '/sell'],
      ['Help and support', '/help'],
      ['Privacy policy', '/privacy'],
      ['Terms and conditions', '/terms'],
    ]) {
      expect(screen.getByRole('link', { name })).toHaveAttribute('href', href)
    }
  })

  it('validates empty Login fields and submits valid credentials', async () => {
    mockLogin.mockResolvedValue({ id: 'u1', roles: ['buyer'] })
    render(
      <MemoryRouter>
        <Login />
      </MemoryRouter>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }))
    expect(screen.getByText('Enter your password.')).toBeInTheDocument()
    expect(mockLogin).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText(/E-mail address/i), { target: { value: 'buyer@pakfind.pk' } })
    fireEvent.change(screen.getByLabelText(/^Password/i), { target: { value: 'Pass1234' } })
    fireEvent.click(screen.getByRole('button', { name: 'Log in' }))
    await waitFor(() => {
      expect(mockLogin).toHaveBeenCalledWith('buyer@pakfind.pk', 'Pass1234')
    })
  })
})
