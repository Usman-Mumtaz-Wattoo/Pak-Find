import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ApiError, api, clearCsrf } from '../api/client'
import type { Role, User } from '../api/types'
import { authCallbackUrl, supabase, supabaseAuthEnabled } from './supabase'

export interface RegistrationDetails {
  email: string
  password: string
  full_name: string
  phone_number: string | null
  role_name: 'buyer' | 'seller'
}

interface AuthState {
  user: User | null
  /** True until the first /auth/me check finishes. */
  loading: boolean
  supabaseAuthEnabled: boolean
  login: (email: string, password: string) => Promise<User>
  register: (details: RegistrationDetails) => Promise<string>
  resendEmailConfirmation: (email: string) => Promise<void>
  requestPasswordReset: (email: string) => Promise<void>
  setSupabasePassword: (password: string) => Promise<void>
  completeSupabaseSession: (accessToken: string) => Promise<User>
  logout: () => Promise<void>
  refreshUser: () => Promise<User | null>
  setUser: (user: User | null) => void
  hasRole: (role: Role) => boolean
}

const AuthContext = createContext<AuthState | null>(null)

/** Remembers that this browser has signed in, so anonymous visitors skip the /auth/me call. */
const HINT_KEY = 'pakfind.session'
function setHint(on: boolean) {
  try {
    if (on) localStorage.setItem(HINT_KEY, '1')
    else localStorage.removeItem(HINT_KEY)
  } catch {
    /* storage unavailable: the session check simply always runs */
  }
}
function mayHaveSession(): boolean {
  try {
    if (localStorage.getItem(HINT_KEY)) return true
  } catch {
    return true
  }
  return /(?:^|;\s*)csrf_token=/.test(document.cookie)
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  const refreshUser = useCallback(async () => {
    try {
      const me = await api<User>('/auth/me')
      setUser(me)
      setHint(true)
      return me
    } catch (error) {
      if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
        setUser(null)
        setHint(false)
        return null
      }
      throw error
    }
  }, [])

  const completeSupabaseSession = useCallback(async (accessToken: string) => {
    const me = await api<User>('/auth/supabase/session', {
      method: 'POST',
      bearerToken: accessToken,
      noRefresh: true,
    })
    setUser(me)
    setHint(true)
    return me
  }, [])

  useEffect(() => {
    let active = true
    const initialize = async () => {
      if (supabase) {
        const { data, error } = await supabase.auth.getSession()
        if (error) throw error
        if (data.session) {
          await completeSupabaseSession(data.session.access_token)
          return
        }
      }
      if (mayHaveSession()) await refreshUser()
    }
    initialize()
      .catch(() => {
        if (active) setUser(null)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [completeSupabaseSession, refreshUser])

  const login = useCallback(async (email: string, password: string) => {
    if (supabase) {
      const { data, error } = await supabase.auth.signInWithPassword({ email, password })
      if (error?.code === 'email_not_confirmed') {
        throw new ApiError(403, 'Confirm your e-mail address before logging in.', 'email_not_verified')
      }
      if (error) throw error
      if (!data.session) throw new Error('Supabase did not create a sign-in session.')
      return completeSupabaseSession(data.session.access_token)
    }
    const me = await api<User>('/auth/login', { method: 'POST', body: { email, password }, noRefresh: true })
    setUser(me)
    setHint(true)
    return me
  }, [completeSupabaseSession])

  const register = useCallback(async (details: RegistrationDetails) => {
    if (!supabase) {
      const created = await api<User>('/auth/register', { method: 'POST', body: details, noRefresh: true })
      return created.email
    }
    const { data, error } = await supabase.auth.signUp({
      email: details.email,
      password: details.password,
      options: {
        emailRedirectTo: authCallbackUrl(details.role_name === 'seller' ? '/seller/setup' : undefined),
        data: {
          full_name: details.full_name,
          phone_number: details.phone_number,
          role_name: details.role_name,
        },
      },
    })
    if (error) throw error
    if (data.session) await completeSupabaseSession(data.session.access_token)
    return data.user?.email ?? details.email
  }, [completeSupabaseSession])

  const resendEmailConfirmation = useCallback(async (email: string) => {
    if (!supabase) {
      await api('/auth/email/send-code', { method: 'POST', body: { email }, noRefresh: true })
      return
    }
    const { error } = await supabase.auth.resend({
      type: 'signup',
      email,
      options: { emailRedirectTo: authCallbackUrl() },
    })
    if (error) throw error
  }, [])

  const requestPasswordReset = useCallback(async (email: string) => {
    if (!supabase) {
      await api('/auth/password/forgot', { method: 'POST', body: { email }, noRefresh: true })
      return
    }
    const { error } = await supabase.auth.resetPasswordForEmail(email, {
      redirectTo: authCallbackUrl('/reset-password'),
    })
    if (error) throw error
  }, [])

  const setSupabasePassword = useCallback(async (password: string) => {
    if (!supabase) throw new Error('Supabase Auth is not enabled.')
    const { error } = await supabase.auth.updateUser({ password })
    if (error) throw error
    await api('/auth/supabase/password-changed', { method: 'POST', noRefresh: true })
    await api('/auth/logout', { method: 'POST', noRefresh: true })
    const { error: signOutError } = await supabase.auth.signOut({ scope: 'global' })
    if (signOutError) throw signOutError
    clearCsrf()
    setHint(false)
    setUser(null)
  }, [])

  const logout = useCallback(async () => {
    let logoutError: unknown
    try {
      if (supabase) {
        const { error } = await supabase.auth.signOut()
        if (error) logoutError = error
      }
    } finally {
      try {
      await api('/auth/logout', { method: 'POST', noRefresh: true })
      } catch (error) {
        logoutError ??= error
      }
      clearCsrf()
      setHint(false)
      setUser(null)
    }
    if (logoutError) throw logoutError
  }, [])

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      supabaseAuthEnabled,
      login,
      register,
      resendEmailConfirmation,
      requestPasswordReset,
      setSupabasePassword,
      completeSupabaseSession,
      logout,
      refreshUser,
      setUser,
      hasRole: (role: Role) => Boolean(user?.roles.includes(role)),
    }),
    [user, loading, login, register, resendEmailConfirmation, requestPasswordReset, setSupabasePassword, completeSupabaseSession, logout, refreshUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
