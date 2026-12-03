import { useMemo } from 'react'
import { Link } from 'react-router-dom'
import { ArrowUpRight } from 'lucide-react'
import type { Category, SearchPage } from '../api/types'
import { CategoryArt, CATEGORY_SLUG_BY_NAME } from './CategoryArt'
import { ProductPhoto } from './ProductPhoto'
import '../styles/categories.css'

/** Project photography (public/images/showcase) for categories that have no listing photo yet. */
const CATEGORY_FALLBACK_PHOTO: Record<string, string> = {
  'fashion-clothing': '/images/showcase/fashion-560.webp',
  'electronics-gadgets': '/images/showcase/electronics-560.webp',
  'home-living': '/images/showcase/boutique-560.webp',
}

export interface CategoryPhoto {
  primary?: string
  backup?: string
}

/**
 * Category photos come from real listings: the newest product photo in each category.
 * Categories with no photographed listing use project photography, then illustrated art.
 */
export function useCategoryPhotos(categories: Category[], catalog: SearchPage | null): Record<string, CategoryPhoto> {
  return useMemo(() => {
    const byName = new Map<string, string>()
    for (const item of catalog?.items ?? []) {
      if (item.primary_image_url && item.listing_type !== 'official_brand' && !byName.has(item.category_name)) {
        byName.set(item.category_name, item.primary_image_url)
      }
    }
    const photos: Record<string, CategoryPhoto> = {}
    for (const c of categories) {
      const listing = byName.get(c.name)
      const own = CATEGORY_FALLBACK_PHOTO[c.slug]
      photos[c.id] = { primary: listing ?? own, backup: listing ? own : undefined }
    }
    return photos
  }, [categories, catalog])
}

export function CategoryPhotoCard({ category, photo, description }: { category: Category; photo?: CategoryPhoto; description?: string | null }) {
  const art = <CategoryArt slug={CATEGORY_SLUG_BY_NAME[category.name] ?? category.slug} size={52} />
  return (
    <Link className="home-cat" to={`/products?category=${encodeURIComponent(category.slug)}`}>
      <span className="home-cat__media">
        <ProductPhoto
          url={photo?.primary}
          alt=""
          width={360}
          height={440}
          fallback={<ProductPhoto url={photo?.backup} alt="" width={360} height={440} fallback={art} />}
        />
      </span>
      <span className="home-cat__label">
        <span>
          {category.name}
          {description && <small className="home-cat__desc">{description}</small>}
        </span>
        <ArrowUpRight size={16} aria-hidden="true" />
      </span>
    </Link>
  )
}
