import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import type { User } from './types'
import { endpoints, getToken, setToken, clearToken } from './api'

// ---------- 全局提示 ----------
interface Toast { id: number; text: string; kind: 'ok' | 'err' }
const ToastCtx = createContext<(text: string, kind?: 'ok' | 'err') => void>(() => {})
export const useToast = () => useContext(ToastCtx)

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const push = useCallback((text: string, kind: 'ok' | 'err' = 'ok') => {
    const id = Date.now() + Math.random()
    setToasts((t) => [...t, { id, text, kind }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 3600)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.kind === 'err' ? 'err' : ''}`}>{t.text}</div>
      ))}
    </ToastCtx.Provider>
  )
}

// ---------- 当前登录用户 ----------
interface AuthState {
  user: User | null
  loading: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => Promise<void>
  refresh: () => Promise<void>
}
const AuthCtx = createContext<AuthState>(null as unknown as AuthState)
export const useAuth = () => useContext(AuthCtx)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    if (!getToken()) { setUser(null); setLoading(false); return }
    try {
      setUser(await endpoints.me())
    } catch {
      clearToken()
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => { void refresh() }, [refresh])

  const login = useCallback(async (username: string, password: string) => {
    const r = await endpoints.login(username, password)
    setToken(r.token)
    setUser(r.user)
  }, [])

  const logout = useCallback(async () => {
    try { await endpoints.logout() } catch { /* 忽略 */ }
    clearToken()
    setUser(null)
  }, [])

  return (
    <AuthCtx.Provider value={{ user, loading, login, logout, refresh }}>
      {children}
    </AuthCtx.Provider>
  )
}

// ---------- 数据加载钩子 ----------
export function useAsync<T>(fn: () => Promise<T>, deps: React.DependencyList) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [tick, setTick] = useState(0)
  const reload = useCallback(() => setTick((x) => x + 1), [])

  useEffect(() => {
    let alive = true
    setLoading(true)
    fn().then((d) => { if (alive) { setData(d); setError(null) } })
      .catch((e) => { if (alive) setError(e?.message ?? '加载失败') })
      .finally(() => { if (alive) setLoading(false) })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick])

  return { data, error, loading, reload, setData, tick }
}

// ---------- 简单视图路由（无第三方路由库） ----------
export type Route =
  | { name: 'communities' }
  | { name: 'community'; id: number; tab?: string }
  | { name: 'share'; id: number }
  | { name: 'my-posts' }
  | { name: 'search' }
  | { name: 'notifications' }
  | { name: 'read-events' }
  | { name: 'audit' }
  | { name: 'events' }
  | { name: 'event'; id: number }
  | { name: 'event-checkin'; id: number }

const RouterCtx = createContext<{ route: Route; go: (r: Route) => void }>(null as unknown as never)
export const useRouter = () => useContext(RouterCtx)

export function RouterProvider({ children }: { children: React.ReactNode }) {
  const [route, setRoute] = useState<Route>({ name: 'communities' })
  const go = useCallback((r: Route) => { setRoute(r); window.scrollTo(0, 0) }, [])
  return <RouterCtx.Provider value={{ route, go }}>{children}</RouterCtx.Provider>
}

export function statusBadge(status: string): { text: string; cls: string } {
  const map: Record<string, { text: string; cls: string }> = {
    pending: { text: '待审/待办', cls: 'amber' },
    approved: { text: '已批准', cls: 'green' },
    rejected: { text: '已拒批', cls: 'red' },
    superseded: { text: '已作废（新版本替代）', cls: 'gray' },
    cancelled: { text: '已取消', cls: 'gray' },
    active: { text: '公开中', cls: 'green' },
    withdrawn: { text: '作者已撤回', cls: 'gray' },
    suspended: { text: '版务停用', cls: 'red' },
    source_deleted: { text: '来源已删除', cls: 'amber' },
    removed: { text: '已移除/撤销', cls: 'red' },
    open: { text: '待处理', cls: 'amber' },
    resolved: { text: '已处置', cls: 'green' },
    dismissed: { text: '已驳回', cls: 'gray' },
  }
  return map[status] ?? { text: status, cls: 'gray' }
}
