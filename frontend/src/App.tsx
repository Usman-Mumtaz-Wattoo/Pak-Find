import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import { RequireAuth, RequireRole } from './auth/guards'
import { SiteLayout } from './components/Layout'
import { Loading } from './components/States'
import Landing from './pages/Landing'
import { Help, NotFound, Privacy, Terms } from './pages/StaticPages'

const Info = (name: 'HowItWorksPage' | 'AboutPage' | 'FaqPage' | 'ContactPage' | 'CategoriesPage' | 'DiscoverPakFindPage') =>
  lazy(() => import('./pages/InfoPages').then((m) => ({ default: m[name] })))
const HowItWorks = Info('HowItWorksPage')
const DiscoverPakFind = Info('DiscoverPakFindPage')
const About = Info('AboutPage')
const Faq = Info('FaqPage')
const Contact = Info('ContactPage')
const CategoriesIndex = Info('CategoriesPage')
const CartPage = lazy(() => import('./pages/Shop').then((m) => ({ default: m.CartPage })))
const CheckoutPage = lazy(() => import('./pages/Shop').then((m) => ({ default: m.CheckoutPage })))
const OrderPlacedPage = lazy(() => import('./pages/Shop').then((m) => ({ default: m.OrderPlacedPage })))
const Storefront = lazy(() => import('./pages/Storefront'))
const SellLanding = lazy(() => import('./pages/Sell').then((m) => ({ default: m.SellLanding })))
const SellerRegister = lazy(() => import('./pages/Sell').then((m) => ({ default: m.SellerRegister })))
const SellerSetup = lazy(() => import('./seller/StorePages').then((m) => ({ default: m.SellerSetup })))
const SellerLayout = lazy(() => import('./seller/SellerLayout'))
const SellerOverview = lazy(() => import('./seller/Overview'))
const SellerStore = lazy(() => import('./seller/StorePages').then((m) => ({ default: m.StoreProfilePage })))
const SellerSettings = lazy(() => import('./seller/StorePages').then((m) => ({ default: m.StoreSettingsPage })))
const SellerProducts = lazy(() => import('./seller/ProductPages').then((m) => ({ default: m.ProductsPage })))
const SellerProductForm = lazy(() => import('./seller/ProductPages').then((m) => ({ default: m.ProductFormPage })))
const SellerOrders = lazy(() => import('./seller/OrderPages').then((m) => ({ default: m.OrdersPage })))
const SellerOrder = lazy(() => import('./seller/OrderPages').then((m) => ({ default: m.OrderDetailPage })))
const SellerEnquiries = lazy(() => import('./seller/InboxPages').then((m) => ({ default: m.EnquiriesPage })))
const SellerBargains = lazy(() => import('./seller/InboxPages').then((m) => ({ default: m.BargainsPage })))
const SellerNotifications = lazy(() => import('./seller/InboxPages').then((m) => ({ default: m.NotificationsPage })))
const SellerReviews = lazy(() => import('./seller/CustomerCare').then((m) => ({ default: m.ReviewsPage })))
const SellerDisputes = lazy(() => import('./seller/CustomerCare').then((m) => ({ default: m.DisputesPage })))
const SellerEarnings = lazy(() => import('./seller/Earnings').then((m) => ({ default: m.EarningsPage })))

const Discover = lazy(() => import('./pages/Discover'))
const ProductDetail = lazy(() => import('./pages/ProductDetail'))
const Compare = lazy(() => import('./pages/Compare'))
const Reels = lazy(() => import('./pages/Reels'))
const ShoppingAdvisor = lazy(() => import('./pages/ShoppingAdvisor'))
const Login = lazy(() => import('./pages/auth/Login'))
const Register = lazy(() => import('./pages/auth/Register'))
const VerifyEmail = lazy(() => import('./pages/auth/VerifyEmail'))
const AuthCallback = lazy(() => import('./pages/auth/AuthCallback'))
const ResetPassword = lazy(() => import('./pages/auth/ResetPassword'))
const VerifyPhone = lazy(() => import('./pages/auth/VerifyPhone'))
const ForgotPassword = lazy(() => import('./pages/auth/ForgotPassword'))
const Account = lazy(() => import('./pages/Account'))
const AdminLayout = lazy(() => import('./admin/AdminLayout'))
const Overview = lazy(() => import('./admin/Overview'))
const People = lazy(() => import('./admin/PeoplePages').then((m) => ({ default: m.UsersPage })))
const Sellers = lazy(() => import('./admin/PeoplePages').then((m) => ({ default: m.SellersPage })))
const Products = lazy(() => import('./admin/CataloguePages').then((m) => ({ default: m.ProductsPage })))
const Categories = lazy(() => import('./admin/CataloguePages').then((m) => ({ default: m.CategoriesPage })))
const Brands = lazy(() => import('./admin/CataloguePages').then((m) => ({ default: m.BrandsPage })))
const Orders = lazy(() => import('./admin/OrderPages').then((m) => ({ default: m.OrdersPage })))
const Disputes = lazy(() => import('./admin/OrderPages').then((m) => ({ default: m.DisputesPage })))
const Reports = lazy(() => import('./admin/OrderPages').then((m) => ({ default: m.ReportsPage })))
const Refunds = lazy(() => import('./admin/OrderPages').then((m) => ({ default: m.RefundsPage })))
const Commission = lazy(() => import('./admin/OrderPages').then((m) => ({ default: m.CommissionPage })))
const Audit = lazy(() => import('./admin/OrderPages').then((m) => ({ default: m.AuditPage })))

export default function App() {
  return (
    <Suspense fallback={<div className="page"><Loading /></div>}>
      <Routes>
        <Route element={<SiteLayout />}>
          <Route index element={<Landing />} />
          <Route path="products" element={<Discover />} />
          <Route path="products/:slug" element={<ProductDetail />} />
          <Route path="compare" element={<Compare />} />
          <Route path="reels" element={<Reels />} />
          <Route path="advisor" element={<ShoppingAdvisor />} />
          <Route path="login" element={<Login />} />
          <Route path="register" element={<Register />} />
          <Route path="verify-email" element={<VerifyEmail />} />
          <Route path="auth/callback" element={<AuthCallback />} />
          <Route path="reset-password" element={<ResetPassword />} />
          <Route path="forgot-password" element={<ForgotPassword />} />
          <Route path="verify-phone" element={<RequireAuth><VerifyPhone /></RequireAuth>} />
          <Route path="account" element={<RequireAuth><Account /></RequireAuth>} />
          <Route path="categories" element={<CategoriesIndex />} />
          <Route path="cart" element={<CartPage />} />
          <Route path="checkout" element={<CheckoutPage />} />
          <Route path="order-placed" element={<RequireAuth><OrderPlacedPage /></RequireAuth>} />
          <Route path="stores/:slug" element={<Storefront />} />
          <Route path="how-it-works" element={<HowItWorks />} />
          <Route path="discover-pakfind" element={<DiscoverPakFind />} />
          <Route path="about" element={<About />} />
          <Route path="faq" element={<Faq />} />
          <Route path="contact" element={<Contact />} />
          <Route path="sell" element={<SellLanding />} />
          <Route path="sell/register" element={<SellerRegister />} />
          <Route path="seller/setup" element={<RequireAuth><SellerSetup /></RequireAuth>} />
          <Route path="help" element={<Help />} />
          <Route path="privacy" element={<Privacy />} />
          <Route path="terms" element={<Terms />} />
          <Route path="*" element={<NotFound />} />
        </Route>
        {/* Seller dashboard: the backend checks seller ownership on every request; RequireRole only shapes navigation. */}
        <Route path="seller" element={<RequireRole role="seller"><SellerLayout /></RequireRole>}>
          <Route index element={<SellerOverview />} />
          <Route path="store" element={<SellerStore />} />
          <Route path="settings" element={<SellerSettings />} />
          <Route path="products" element={<SellerProducts />} />
          <Route path="products/new" element={<SellerProductForm />} />
          <Route path="products/:id/edit" element={<SellerProductForm />} />
          <Route path="orders" element={<SellerOrders />} />
          <Route path="orders/:id" element={<SellerOrder />} />
          <Route path="enquiries" element={<SellerEnquiries />} />
          <Route path="bargains" element={<SellerBargains />} />
          <Route path="notifications" element={<SellerNotifications />} />
          <Route path="reviews" element={<SellerReviews />} />
          <Route path="disputes" element={<SellerDisputes />} />
          <Route path="earnings" element={<SellerEarnings />} />
        </Route>
        <Route path="admin" element={<RequireRole role="admin"><AdminLayout /></RequireRole>}>
          <Route index element={<Overview />} />
          <Route path="users" element={<People />} />
          <Route path="sellers" element={<Sellers />} />
          <Route path="products" element={<Products />} />
          <Route path="categories" element={<Categories />} />
          <Route path="brands" element={<Brands />} />
          <Route path="orders" element={<Orders />} />
          <Route path="disputes" element={<Disputes />} />
          <Route path="reports" element={<Reports />} />
          <Route path="refunds" element={<Refunds />} />
          <Route path="commission" element={<Commission />} />
          <Route path="audit" element={<Audit />} />
        </Route>
      </Routes>
    </Suspense>
  )
}
