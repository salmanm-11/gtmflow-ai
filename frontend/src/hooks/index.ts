import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query'
import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router'
import { toast } from 'sonner'
import { api, type Params } from '@/services/api'
import type { Me, Member } from '@/types'

/** GET with caching. The path and parameters are the cache key. */
export function useApi<T>(path: string | null, params?: Params, options: { poll?: number | false | ((data: T | undefined) => number | false) } = {}) {
  const { poll } = options
  return useQuery<T>({
    queryKey: [path, params ?? {}], queryFn: () => api.get<T>(path!, params), enabled: path !== null, placeholderData: keepPreviousData,
    refetchInterval: typeof poll === 'function' ? (query) => poll(query.state.data as T | undefined) : poll,
  })
}

/** Write, show a toast, and refresh every active query whose path starts with one of `refresh`. */
export function useAction<V, R = unknown>(fn: (input: V) => Promise<R>, options: { success?: string | ((result: R) => string | null); refresh?: string[]; onDone?: (result: R) => void } = {}) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: async (result) => {
      const text = typeof options.success === 'function' ? options.success(result) : options.success
      if (text) toast.success(text)
      options.onDone?.(result)
      const match = (key: QueryKey) => !options.refresh || options.refresh.some((prefix) => String(key[0]).startsWith(prefix))
      await client.invalidateQueries({ predicate: (query) => match(query.queryKey) })
    },
    onError: (error) => toast.error(error.message),
  })
}

export const useMe = () => useQuery<Me>({ queryKey: ['/auth/me'], queryFn: () => api.get<Me>('/auth/me'), staleTime: 60_000, retry: false })
export function useCan() {
  const { data } = useMe()
  return useCallback((permission: string) => data?.permissions.includes(permission) ?? false, [data])
}
export const useMembers = () => useApi<Member[]>('/members')

export function useDebounced<T>(value: T, delay = 300) {
  const [debounced, set] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => set(value), delay)
    return () => clearTimeout(timer)
  }, [value, delay])
  return debounced
}

/** Filters live in the URL, so views can be shared and survive a reload. */
export function useFilters() {
  const [search, setSearch] = useSearchParams()
  const get = (key: string) => search.get(key) ?? ''
  const set = useCallback((changes: Record<string, string | number | null>) => {
    setSearch((current) => {
      const next = new URLSearchParams(current)
      if (!('page' in changes)) next.delete('page')
      for (const [key, value] of Object.entries(changes)) if (value === null || value === '') next.delete(key)
      else next.set(key, String(value))
      return next
    }, { replace: true })
  }, [setSearch])
  return { get, set, page: Math.max(1, Number(get('page')) || 1), search }
}

export function useTheme() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const toggle = () => {
    const next = !dark
    document.documentElement.classList.toggle('dark', next)
    try { localStorage.setItem('theme', next ? 'dark' : 'light') } catch { /* storage is blocked */ }
    setDark(next)
  }
  return { dark, toggle }
}
