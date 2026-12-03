# PakFind API Reference

Generated from the code by `backend/scripts/export_api_docs.py`; the machine-readable contract is `docs/openapi.json` (OpenAPI 3). Base path: `/api/v1`. Money is integer **paisa** (100 paisa = 1 PKR). Errors: `{"detail", "error", "request_id"}`. See `docs/FRONTEND_INTEGRATION.md` for the auth flow.

Endpoints: 143

## Admin

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/admin/audit-logs` | admin | Audit trail (Admin) |
| GET | `/api/v1/admin/brand-listings` | admin | All brand listings incl. inactive (Admin) |
| POST | `/api/v1/admin/brand-listings` | admin | Create an official brand listing (Admin) |
| PATCH | `/api/v1/admin/brand-listings/{listing_id}` | admin | Update or re-verify a brand listing (Admin) |
| GET | `/api/v1/admin/brands` | admin | All brands incl. inactive (Admin) |
| GET | `/api/v1/admin/categories` | admin | All categories incl. inactive (Admin) |
| GET | `/api/v1/admin/commission/payments` | admin | List commission payments (Admin) |
| POST | `/api/v1/admin/commission/payments` | admin | Record a seller's commission payment (Admin) |
| POST | `/api/v1/admin/commission/payments/{payment_id}/attachments` | admin | Attach evidence to a commission payment (Admin) |
| GET | `/api/v1/admin/commission/payments/{payment_id}/attachments/{attachment_id}` | admin | Download commission payment evidence (Admin) |
| POST | `/api/v1/admin/commission/payments/{payment_id}/review` | admin | Verify or reject a commission payment (Admin) |
| GET | `/api/v1/admin/disputes` | admin | List Customer Disputes (Admin Only) |
| POST | `/api/v1/admin/disputes/{id}/resolve` | admin | Resolve Customer Dispute (Admin Only) |
| GET | `/api/v1/admin/orders` | admin | Browse orders (Admin) |
| POST | `/api/v1/admin/orders/{order_id}/delivery-otp/reissue` | admin | Authorise a new delivery code after a block (Admin) |
| GET | `/api/v1/admin/orders/{order_id}/delivery-otps` | admin | Delivery code issuance history (Admin) |
| POST | `/api/v1/admin/orders/{order_id}/delivery-override` | admin | Confirm delivery without the buyer's code (Admin Only) |
| POST | `/api/v1/admin/orders/{order_id}/legacy-refund` | admin | Create the refund record for a pre-Batch-4 'refund_due' order (Admin) |
| GET | `/api/v1/admin/product-reports` | admin | Product reports queue (Admin) |
| POST | `/api/v1/admin/product-reports/{report_id}/review` | admin | Review a product report (Admin) |
| GET | `/api/v1/admin/products` | admin | Browse all products (Admin) |
| PATCH | `/api/v1/admin/products/{product_id}/status` | admin | Take a product down or restore it (Admin) |
| GET | `/api/v1/admin/refunds` | admin | Refunds owed and paid (Admin) |
| POST | `/api/v1/admin/refunds/{refund_id}/record-payment` | admin | Record that a refund was paid to the buyer (Admin) |
| GET | `/api/v1/admin/review-reports` | admin | Review reports queue (Admin) |
| POST | `/api/v1/admin/review-reports/{report_id}/review` | admin | Dismiss a review report or hide the review (Admin) |
| PATCH | `/api/v1/admin/reviews/{review_id}/status` | admin | Hide or restore a review (Admin) |
| GET | `/api/v1/admin/sellers` | admin | Browse storefronts (Admin) |
| GET | `/api/v1/admin/sellers/pending` | admin | List Pending Seller Verification Queue |
| GET | `/api/v1/admin/sellers/{seller_id}/commission/credits` | admin | Seller commission credits (Admin) |
| GET | `/api/v1/admin/sellers/{seller_id}/commission/ledger` | admin | Seller commission ledger (Admin) |
| GET | `/api/v1/admin/sellers/{seller_id}/commission/statement` | admin | Seller commission statement (Admin) |
| GET | `/api/v1/admin/sellers/{seller_id}/documents/{document_id}/download` | admin | Download Private Seller Document (Admin Only) |
| PATCH | `/api/v1/admin/sellers/{seller_id}/verify` | admin | Execute Seller Verification Decision |
| GET | `/api/v1/admin/settlements/pending` | admin | List Pending Settlement Commissions (Admin Only) |
| POST | `/api/v1/admin/settlements/process/{seller_id}` | admin | Process Seller Payout Batch (Admin Only) |
| GET | `/api/v1/admin/summary` | admin | Platform overview counts (Admin) |
| GET | `/api/v1/admin/users` | admin | Find users (Admin) |
| PATCH | `/api/v1/admin/users/{user_id}/status` | admin | Suspend or reactivate an account (Admin) |

## Authentication

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/change-password` | signed in | Change my password |
| POST | `/api/v1/auth/email/send-code` | public | E-mail a verification code |
| POST | `/api/v1/auth/email/verify-code` | public | Verify an e-mail address with its code |
| POST | `/api/v1/auth/login` | public | Authenticate User & Issue Session Cookies |
| POST | `/api/v1/auth/logout` | public | Terminate User Session |
| GET | `/api/v1/auth/me` | signed in | Get Current Authenticated User |
| PATCH | `/api/v1/auth/me` | signed in | Update my name or phone number |
| POST | `/api/v1/auth/password/forgot` | public | E-mail a password reset code |
| POST | `/api/v1/auth/password/reset` | public | Set a new password with a reset code |
| POST | `/api/v1/auth/password/verify-code` | public | Check a password reset code before choosing a new password |
| POST | `/api/v1/auth/phone/send-code` | signed in | Send a phone verification code by SMS (signed in) |
| POST | `/api/v1/auth/phone/verify-code` | signed in | Verify my mobile number with its code |
| POST | `/api/v1/auth/refresh` | public | Rotate Refresh Token and Issue New Session Cookies |
| POST | `/api/v1/auth/register` | public | Register New User Account |
| POST | `/api/v1/auth/request-password-reset` | public | Request Password Reset Link |
| POST | `/api/v1/auth/resend-verification` | signed in | Send the e-mail verification code again (signed in) |
| POST | `/api/v1/auth/reset-password` | public | Confirm Password Reset |
| POST | `/api/v1/auth/verify-email` | public | Verify User Email Address |

## Brand Listings (external)

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/brand-listings` | public | Search official brand listings |
| GET | `/api/v1/brand-listings/{listing_id}/visit` | public | Go to the brand's official product page |
| GET | `/api/v1/brand-listings/{slug}` | public | Brand listing details |

## Brands

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/brands` | public | List active brands |
| POST | `/api/v1/brands` | admin | Create a brand |
| PATCH | `/api/v1/brands/{brand_id}` | admin | Update a brand |

## Categories

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/categories` | public | List active categories |
| POST | `/api/v1/categories` | admin | Create a category |
| DELETE | `/api/v1/categories/{category_id}` | admin | Delete an unused category |
| PATCH | `/api/v1/categories/{category_id}` | admin | Update a category |

## Disputes

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| POST | `/api/v1/disputes` | signed in | File an order dispute |
| GET | `/api/v1/disputes/admin/all` | admin | List all dispute cases (Admin Only) — deprecated alias *(deprecated)* |
| POST | `/api/v1/disputes/admin/{id}/resolve` | admin | Resolve dispute case (Admin Only) — deprecated alias *(deprecated)* |
| GET | `/api/v1/disputes/me` | signed in | List current user's disputes |
| GET | `/api/v1/disputes/{id}` | signed in | Dispute details (buyer, seller or admin) |
| POST | `/api/v1/disputes/{id}/messages` | signed in | Append message to dispute thread |

## Health

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/health` | public | Liveness Check |
| GET | `/api/v1/health/ready` | public | Readiness Check |

## Notifications

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/notifications` | signed in | List current user notifications |
| POST | `/api/v1/notifications/read-all` | signed in | Mark all notifications as read |
| GET | `/api/v1/notifications/unread-count` | signed in | Get unread notifications count |
| PATCH | `/api/v1/notifications/{id}/read` | signed in | Mark notification as read |

## Orders

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/orders/buyer` | signed in | List buyer's order history |
| POST | `/api/v1/orders/checkout` | signed in | Checkout shopping cart |
| GET | `/api/v1/orders/seller` | signed in | List seller's store orders |
| GET | `/api/v1/orders/{order_id}` | signed in | Order details (buyer, seller or admin) |
| POST | `/api/v1/orders/{order_id}/cancel` | signed in | Cancel my order (buyer) |
| POST | `/api/v1/orders/{order_id}/cod-collection` | signed in | Record cash collected on delivery (seller/admin) |
| POST | `/api/v1/orders/{order_id}/confirm-delivery` | signed in | Confirm delivery with the buyer's code (seller) |
| POST | `/api/v1/orders/{order_id}/delivery-otp` | signed in | Get a delivery code (buyer) |
| GET | `/api/v1/orders/{order_id}/refunds` | signed in | Refunds for an order (buyer, seller or admin) |
| PATCH | `/api/v1/orders/{order_id}/status` | signed in | Update order fulfillment status |

## Other

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/` | public | Root Endpoint |
| GET | `/health` | public | Liveness Check |
| GET | `/health/ready` | public | Readiness Check |

## Payments

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| POST | `/api/v1/payments/initiate` | signed in | Initiate payment transaction |
| POST | `/api/v1/payments/verify` | public | Verify payment callback / webhook |

## Product Enquiries

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| POST | `/api/v1/enquiries` | signed in | Submit product enquiry |
| GET | `/api/v1/enquiries/buyer` | signed in | List buyer's enquiries |
| GET | `/api/v1/enquiries/seller` | signed in | List seller's received enquiries |
| GET | `/api/v1/enquiries/{enquiry_id}` | signed in | Enquiry thread (participants) |
| POST | `/api/v1/enquiries/{enquiry_id}/reply` | signed in | Reply to an enquiry |

## Products

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| POST | `/api/v1/products` | signed in | Create a new product |
| GET | `/api/v1/products/compare` | public | Compare 2 to 4 public products side by side |
| GET | `/api/v1/products/me` | signed in | List seller's owned products |
| GET | `/api/v1/products/me/inventory-review` | signed in | Products that cannot be bought because stock is 0 |
| GET | `/api/v1/products/public/{slug}` | public | Public product details by slug |
| DELETE | `/api/v1/products/{product_id}` | signed in | Delete owned product |
| PATCH | `/api/v1/products/{product_id}` | signed in | Update owned product |
| POST | `/api/v1/products/{product_id}/reports` | signed in | Report a product (e.g. suspected counterfeit) |

## Reviews & Ratings

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| POST | `/api/v1/reviews` | signed in | Review a delivered item |
| GET | `/api/v1/reviews/me` | signed in | My reviews |
| GET | `/api/v1/reviews/product/{product_id}` | public | Published reviews of a product (public) |
| GET | `/api/v1/reviews/product/{product_id}/summary` | public | Rating summary of a product (public) |
| GET | `/api/v1/reviews/seller/{seller_id}` | public | Published reviews of a seller (public) |
| GET | `/api/v1/reviews/seller/{seller_id}/summary` | public | Rating summary of a seller (public) |
| PATCH | `/api/v1/reviews/{review_id}` | signed in | Edit my review |
| POST | `/api/v1/reviews/{review_id}/reply` | signed in | Seller reply (once) |
| POST | `/api/v1/reviews/{review_id}/reports` | signed in | Report a review |

## Search & Discovery

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/search/cities` | public | Get active seller cities |
| GET | `/api/v1/search/products` | public | Multi-facet product search |
| POST | `/api/v1/search/sync-embeddings` | admin | Refresh a product's search text chunk (Admin) |

## Seller Documents

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/sellers/me/documents` | signed in | List Owned Storefront Documents |
| POST | `/api/v1/sellers/me/documents` | signed in | Upload Seller Verification Document |

## Sellers

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/sellers/me` | signed in | Get My Seller Profile |
| PATCH | `/api/v1/sellers/me` | signed in | Update My Seller Profile |
| POST | `/api/v1/sellers/onboard` | signed in | Create Seller Storefront Profile |
| GET | `/api/v1/sellers/{slug_or_id}` | public | View Public Seller Storefront |

## Settlements

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/settlements/admin/pending` | admin | List pending settlement commissions (Admin Only) |
| POST | `/api/v1/settlements/admin/process/{seller_id}` | admin | Create seller payout batch (Admin Only) — deprecated alias *(deprecated)* |
| GET | `/api/v1/settlements/commission/credits` | signed in | My commission credits |
| GET | `/api/v1/settlements/commission/ledger` | signed in | My COD commission ledger |
| GET | `/api/v1/settlements/commission/payments` | signed in | My commission payments |
| POST | `/api/v1/settlements/commission/payments` | signed in | Record a commission payment made to PakFind |
| POST | `/api/v1/settlements/commission/payments/{payment_id}/attachments` | signed in | Attach a receipt/screenshot to my commission payment |
| GET | `/api/v1/settlements/commission/statement` | signed in | My commission statement for a period |
| GET | `/api/v1/settlements/me` | signed in | Get current seller balance summary |

## Shopping Cart

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| GET | `/api/v1/cart` | signed in | View shopping cart |
| POST | `/api/v1/cart` | signed in | Add item to shopping cart |
| DELETE | `/api/v1/cart/{cart_item_id}` | signed in | Remove item from cart |
| PATCH | `/api/v1/cart/{cart_item_id}` | signed in | Change the quantity of a cart line |

## Smart Bargaining

| Method | Path | Access | Summary |
| --- | --- | --- | --- |
| POST | `/api/v1/bargains` | signed in | Submit bargain offer |
| GET | `/api/v1/bargains/buyer` | signed in | List buyer's bargain sessions |
| GET | `/api/v1/bargains/seller` | signed in | List seller's received bargain requests |
| GET | `/api/v1/bargains/{session_id}` | signed in | Bargaining session details (participants) |
| POST | `/api/v1/bargains/{session_id}/respond` | signed in | Respond to bargain session |
