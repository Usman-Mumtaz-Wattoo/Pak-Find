import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { useAuth } from '../../auth/AuthContext'
import { landingFor } from '../../auth/roles'
import { supabase } from '../../auth/supabase'
import { AuthShell } from './AuthShell'
import { Notice } from '../../components/States'

function safeNextPath(next: string | null): string | null {
  if (!next) return null
  try {
    const destination = new URL(next, window.location.origin)
    if (destination.origin !== window.location.origin) return null
    return `${destination.pathname}${destination.search}${destination.hash}`
  } catch {
    return null
  }
}

export default function AuthCallback() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const { completeSupabaseSession } = useAuth()
  const [error, setError] = useState<string | null>(null)
  const completion = useRef<Promise<import('../../api/types').User> | null>(null)
  const code = params.get('code')
  const next = params.get('next')
  const errorDescription = params.get('error_description')

  useEffect(() => {
    let active = true
    if (!completion.current) {
      completion.current = (async () => {
        if (!supabase) throw new Error('Supabase Auth is not configured for this website.')
        if (!code) throw new Error(errorDescription ?? 'The confirmation link is invalid or expired.')
        const { data, error: exchangeError } = await supabase.auth.exchangeCodeForSession(code)
        if (exchangeError) throw exchangeError
        if (!data.session) throw new Error('The confirmation link did not create a session.')
        return completeSupabaseSession(data.session.access_token)
      })()
    }

    completion.current
      .then((user) => {
        if (active) navigate(safeNextPath(next) ?? landingFor(user, null), { replace: true })
      })
      .catch((reason: unknown) => {
        if (active) setError(reason instanceof Error ? reason.message : 'Could not complete e-mail confirmation.')
      })
    return () => {
      active = false
    }
  }, [code, completeSupabaseSession, errorDescription, navigate, next])

  return (
    <AuthShell title="Confirming your e-mail">
      {error ? (
        <>
          <Notice tone="error">{error}</Notice>
          <p className="auth__switch"><Link to="/login">Go to log in</Link></p>
        </>
      ) : (
        <p className="small muted">Please wait while we finish signing you in.</p>
      )}
    </AuthShell>
  )
}
