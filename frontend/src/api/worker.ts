import { appConfig } from '../config/app.config'
import type { Profile, VisitPage } from '../types'

let nextSourceRequest = 0
let sourceQueue: Promise<void> = Promise.resolve()

async function post<T>(path: string, body: object): Promise<T> {
  const response = await fetch(`${appConfig.workerUrl}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    cache: 'no-store',
    signal: AbortSignal.timeout(appConfig.requestTimeoutMs),
  })
  const data: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const message = data && typeof data === 'object' && 'error' in data
      ? (data as { error?: { message?: string } }).error?.message
      : null
    throw new Error(message || `Błąd Workera (${response.status}).`)
  }
  return data as T
}

function sourcePost<T>(path: string, body: object): Promise<T> {
  const task = sourceQueue.then(async () => {
    const wait = Math.max(0, nextSourceRequest - Date.now())
    if (wait) await new Promise(resolve => setTimeout(resolve, wait))
    nextSourceRequest = Date.now() + appConfig.requestDelayMs
    return post<T>(path, body)
  })
  sourceQueue = task.then(() => undefined, () => undefined)
  return task
}

export async function createSession(userIds: number[], turnstileToken: string) {
  return post<{ sessionToken: string; expiresAt: number }>('/api/session', { userIds, turnstileToken })
}

export async function fetchProfile(userId: number, sessionToken: string) {
  return sourcePost<Profile>('/api/profile', { userId, sessionToken })
}

export async function fetchVisits(userId: number, sessionToken: string, cursor: string): Promise<VisitPage> {
  return sourcePost<VisitPage>('/api/visits', { userId, sessionToken, cursor })
}
