export class ApiError extends Error {
  constructor(message: string, public status: number, public code: string, public requestId?: string) {
    super(message)
  }
}

const BASE = `${import.meta.env.VITE_API_URL ?? ''}/api/v1`
export type Params = Record<string, string | number | boolean | null | undefined>

export function toQuery(params?: Params) {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params ?? {})) if (value !== undefined && value !== null && value !== '') search.set(key, String(value))
  const text = search.toString()
  return text ? `?${text}` : ''
}

/** Raised when the session ends, so the app can return to the sign-in page. */
export const sessionEnded = new EventTarget()

export async function request(method: string, path: string, options: { body?: unknown; params?: Params; headers?: Record<string, string> } = {}) {
  const isForm = options.body instanceof FormData
  let response: Response
  try {
    response = await fetch(BASE + path + toQuery(options.params), {
      method, credentials: 'include',
      headers: { 'X-Requested-With': 'gtmflow', ...(options.body !== undefined && !isForm ? { 'Content-Type': 'application/json' } : {}), ...options.headers },
      body: options.body === undefined ? undefined : isForm ? (options.body as FormData) : JSON.stringify(options.body),
    })
  } catch {
    throw new ApiError('The server cannot be reached. Check your connection and try again.', 0, 'network')
  }
  if (!response.ok) {
    const error = await response.json().then((data) => data?.error).catch(() => null)
    if (response.status === 401 && !path.startsWith('/auth/')) sessionEnded.dispatchEvent(new Event('ended'))
    throw new ApiError(error?.message ?? `The server returned an error (${response.status})`, response.status, error?.code ?? 'error', error?.request_id)
  }
  return response
}

async function json<T>(method: string, path: string, body?: unknown, params?: Params, headers?: Record<string, string>): Promise<T> {
  const response = await request(method, path, { body, params, headers })
  return (response.status === 204 ? undefined : await response.json()) as T
}

export const api = {
  get: <T>(path: string, params?: Params) => json<T>('GET', path, undefined, params),
  post: <T>(path: string, body: unknown = {}, headers?: Record<string, string>) => json<T>('POST', path, body, undefined, headers),
  put: <T>(path: string, body: unknown) => json<T>('PUT', path, body),
  patch: <T>(path: string, body: unknown) => json<T>('PATCH', path, body),
  delete: (path: string) => json<void>('DELETE', path),
}
