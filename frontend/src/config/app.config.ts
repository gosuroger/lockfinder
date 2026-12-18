export const appConfig = {
  maxProfiles: 10,
  workerUrl: import.meta.env.VITE_WORKER_URL || 'http://localhost:8787',
  turnstileSiteKey: import.meta.env.VITE_TURNSTILE_SITE_KEY || '',
  basePath: import.meta.env.BASE_URL,
  defaultVisitMode: 'none' as const,
  defaultSort: 'rating' as const,
  playerFilterEnabledByDefault: true,
  hidePreparationByDefault: true,
  requestDelayMs: 1500,
  requestTimeoutMs: 15000,
  diagnosticLogging: false,
}
