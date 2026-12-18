export interface RateLimiter {
  limit(options: { key: string }): Promise<{ success: boolean }>;
}

export interface Env {
  ALLOWED_ORIGINS: string;
  TURNSTILE_SECRET_KEY: string;
  SESSION_SIGNING_KEY: string;
  MAX_HISTORY_PAGES: string;
  SESSION_TTL_SECONDS: string;
  ANALYSIS_LIMITER: RateLimiter;
  PROFILE_LIMITER: RateLimiter;
  HISTORY_LIMITER: RateLimiter;
}

export class ApiError extends Error {
  constructor(
    public readonly code: string,
    public readonly status: number,
    message: string,
    public readonly retryAfter?: string,
  ) {
    super(message);
  }
}

export interface Session {
  kind: "session";
  origin: string;
  ids: number[];
  exp: number;
}

export interface Cursor {
  kind: "cursor";
  origin: string;
  userId: number;
  exp: number;
  visitsPath: string;
  total: number;
  page: number;
  props: Record<string, unknown> | null;
}
