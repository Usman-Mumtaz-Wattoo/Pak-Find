"""Input bounds shared by schemas.

Money above PKR 1 billion or stock above one million units is rejected with 422.
Without these bounds, sums such as price x quantity could overflow PostgreSQL
BIGINT/INTEGER columns and surface as HTTP 500 (Batch 7 audit).
"""

MAX_PAISA = 100_000_000_000  # PKR 1,000,000,000
MAX_STOCK = 1_000_000
MAX_CART_QUANTITY = 100
