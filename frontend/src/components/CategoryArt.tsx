import { CategoryIcon } from './CategoryIcon'

/** Soft pastel illustration tile for a category (used where no product photo exists). */
const TONES: Record<string, string> = {
  'fashion-clothing': 'peach',
  'shoes-footwear': 'butter',
  'electronics-gadgets': 'lavender',
  'beauty-skincare': 'peach',
  groceries: 'mint',
  'home-living': 'butter',
  accessories: 'lavender',
  sports: 'mint',
  'kids-baby': 'butter',
  'books-stationery': 'lavender',
}

export const CATEGORY_SLUG_BY_NAME: Record<string, string> = {
  'Fashion & Clothing': 'fashion-clothing',
  'Shoes & Footwear': 'shoes-footwear',
  'Electronics & Gadgets': 'electronics-gadgets',
  'Beauty & Skincare': 'beauty-skincare',
  Groceries: 'groceries',
  'Home & Living': 'home-living',
  Accessories: 'accessories',
  Sports: 'sports',
  'Kids & Baby': 'kids-baby',
  'Books & Stationery': 'books-stationery',
}

export function toneFor(slug?: string | null): string {
  return (slug && TONES[slug]) || 'mint'
}

export function CategoryArt({ slug, size = 56, className = '' }: { slug?: string | null; size?: number; className?: string }) {
  return (
    <span className={`cat-art cat-art--${toneFor(slug)} ${className}`.trim()} aria-hidden="true">
      <span className="cat-art__orb" />
      <span className="cat-art__orb cat-art__orb--small" />
      <span className="cat-art__icon">
        <CategoryIcon slug={slug} size={size} />
      </span>
    </span>
  )
}
