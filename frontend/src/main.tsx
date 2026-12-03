import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import App from './App'
import { AuthProvider } from './auth/AuthContext'
import { ThemeProvider } from './theme/ThemeContext'
import { CartProvider } from './cart/CartContext'
import { CompareProvider } from './compare/CompareContext'
import { WishlistProvider } from './wishlist/WishlistContext'
import '@fontsource-variable/plus-jakarta-sans/wght.css'
import '@fontsource-variable/inter/wght.css'
import '@fontsource/noto-nastaliq-urdu/500.css'
import './styles/global.css'
import './styles/layout.css'
import './styles/luxury-system.css'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <BrowserRouter>
        <AuthProvider>
          <WishlistProvider>
            <CompareProvider>
              <CartProvider>
                <App />
              </CartProvider>
            </CompareProvider>
          </WishlistProvider>
        </AuthProvider>
      </BrowserRouter>
    </ThemeProvider>
  </StrictMode>,
)
