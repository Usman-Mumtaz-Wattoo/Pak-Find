import { createClient } from '@supabase/supabase-js'

const url = import.meta.env.VITE_SUPABASE_URL?.trim()
const publicKey = import.meta.env.VITE_SUPABASE_ANON_KEY?.trim()

if (Boolean(url) !== Boolean(publicKey)) {
  throw new Error('Set both VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to enable Supabase Auth.')
}

export const supabase = url && publicKey ? createClient(url, publicKey) : null
export const supabaseAuthEnabled = supabase !== null

export function authCallbackUrl(next?: string): string {
  const callback = new URL('/auth/callback', window.location.origin)
  if (next) callback.searchParams.set('next', next)
  return callback.toString()
}
