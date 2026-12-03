from fastapi import APIRouter
from app.api.v1.endpoints import (
    admin,
    admin_console,
    assistant,
    auth,
    bargains,
    brand_listings,
    brands,
    buyer_activity,
    cart,
    categories,
    disputes,
    documents,
    enquiries,
    health,
    image_search,
    media,
    notifications,
    orders,
    part2_integrations,
    payments,
    products,
    reviews,
    search,
    sellers,
    settlements,
    shopping_advisor,
    url_search,
    wishlist,
)

api_router = APIRouter()
api_router.include_router(health.router, tags=["Health"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(documents.router, prefix="/sellers/me/documents", tags=["Seller Documents"])
api_router.include_router(sellers.router, prefix="/sellers", tags=["Sellers"])
api_router.include_router(admin.router, prefix="/admin", tags=["Admin"])
api_router.include_router(admin_console.router, prefix="/admin", tags=["Admin"])
api_router.include_router(categories.router, prefix="/categories", tags=["Categories"])
api_router.include_router(brands.router, prefix="/brands", tags=["Brands"])
api_router.include_router(brand_listings.router, prefix="/brand-listings", tags=["Brand Listings (external)"])
api_router.include_router(buyer_activity.addresses_router, prefix="/addresses", tags=["Saved Addresses"])
api_router.include_router(buyer_activity.history_router, tags=["Buyer History"])
api_router.include_router(products.router, prefix="/products", tags=["Products"])
api_router.include_router(reviews.router, prefix="/reviews", tags=["Reviews & Ratings"])
api_router.include_router(search.router, prefix="/search", tags=["Search & Discovery"])
api_router.include_router(image_search.router, prefix="/search", tags=["Image Search"])
api_router.include_router(url_search.router, prefix="/search", tags=["URL Search"])
api_router.include_router(enquiries.router, prefix="/enquiries", tags=["Product Enquiries"])
api_router.include_router(assistant.router, prefix="/assistant", tags=["Communication Assistant"])
api_router.include_router(shopping_advisor.router, prefix="/shopping-advisor", tags=["Personal Shopping Advisor"])
api_router.include_router(bargains.router, prefix="/bargains", tags=["Smart Bargaining"])
api_router.include_router(cart.router, prefix="/cart", tags=["Shopping Cart"])
api_router.include_router(wishlist.router, prefix="/wishlist", tags=["Wishlist"])
api_router.include_router(orders.router, prefix="/orders", tags=["Orders"])
api_router.include_router(payments.router, prefix="/payments", tags=["Payments"])
api_router.include_router(settlements.router, prefix="/settlements", tags=["Settlements"])
api_router.include_router(disputes.router, prefix="/disputes", tags=["Disputes"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["Notifications"])
api_router.include_router(media.router, prefix="/media", tags=["Media"])
api_router.include_router(part2_integrations.router, tags=["Part 2 Integrations"])
