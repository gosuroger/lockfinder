import { parseHistory, parseProfile } from "./parser";
import { readJson, sign, validUserId, verify } from "./security";
import { source, validVisitsPath } from "./upstream";
import { ApiError, type Cursor, type Env, type RateLimiter, type Session } from "./types";

function configInt(value: string, min: number, max: number): number {
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed < min || parsed > max) throw new ApiError("INTERNAL_ERROR", 503, "Nieprawidłowa konfiguracja Workera.");
  return parsed;
}

async function limit(limiter: RateLimiter, request: Request): Promise<void> {
  const ip = request.headers.get("CF-Connecting-IP");
  if (!ip || !limiter) throw new ApiError("INTERNAL_ERROR", 503, "Brak konfiguracji ograniczania żądań.");
  if (!(await limiter.limit({ key: ip })).success) throw new ApiError("RATE_LIMITED", 429, "Zbyt wiele żądań.", "60");
}

async function turnstile(token: unknown, origin: string, env: Env): Promise<void> {
  if (typeof token !== "string" || token.length < 1 || token.length > 2048 || !env.TURNSTILE_SECRET_KEY) {
    throw new ApiError("TURNSTILE_FAILED", 403, "Weryfikacja Turnstile nie powiodła się.");
  }
  let response: Response;
  try {
    response = await fetch("https://challenges.cloudflare.com/turnstile/v0/siteverify", {
      method: "POST",
      body: new URLSearchParams({ secret: env.TURNSTILE_SECRET_KEY, response: token }),
      signal: AbortSignal.timeout(10000),
    });
  } catch {
    throw new ApiError("TURNSTILE_FAILED", 503, "Weryfikacja Turnstile jest niedostępna.");
  }
  if (!response.ok) throw new ApiError("TURNSTILE_FAILED", 503, "Weryfikacja Turnstile jest niedostępna.");
  let result: { success?: boolean; hostname?: string };
  try { result = await response.json(); } catch { throw new ApiError("TURNSTILE_FAILED", 503, "Nieprawidłowa odpowiedź Turnstile."); }
  const hostname = new URL(origin).hostname;
  const localTest = env.TURNSTILE_SECRET_KEY === "1x0000000000000000000000000000000AA" &&
    (hostname === "localhost" || hostname === "127.0.0.1") && result.hostname === "example.com";
  if (result.success !== true || (result.hostname !== hostname && !localTest)) {
    throw new ApiError("TURNSTILE_FAILED", 403, "Weryfikacja Turnstile nie powiodła się.");
  }
}

async function handler(request: Request, env: Env, origin: string): Promise<unknown> {
  const path = new URL(request.url).pathname;
  if (request.method === "GET" && path === "/api/health") return { ok: true };
  if (request.method !== "POST") throw new ApiError("NOT_FOUND", 404, "Nie znaleziono endpointu.");
  const data = await readJson(request);
  if (path === "/api/session") {
    await limit(env.ANALYSIS_LIMITER, request);
    if (!Array.isArray(data.userIds) || data.userIds.length < 1 || data.userIds.length > 10 ||
        !data.userIds.every(validUserId) || new Set(data.userIds).size !== data.userIds.length) {
      throw new ApiError("INVALID_USER_ID", 400, "Podaj od 1 do 10 różnych numerycznych identyfikatorów.");
    }
    await turnstile(data.turnstileToken, origin, env);
    const exp = Math.floor(Date.now() / 1000) + configInt(env.SESSION_TTL_SECONDS, 60, 1800);
    return { sessionToken: await sign({ kind: "session", origin, ids: data.userIds, exp }, env.SESSION_SIGNING_KEY), expiresAt: exp };
  }
  if (path !== "/api/profile" && path !== "/api/visits") throw new ApiError("NOT_FOUND", 404, "Nie znaleziono endpointu.");
  const session = await verify<Session>(data.sessionToken, env.SESSION_SIGNING_KEY, "session", origin);
  if (!validUserId(data.userId) || !Array.isArray(session.ids) || !session.ids.includes(data.userId)) {
    throw new ApiError("INVALID_USER_ID", 400, "Identyfikator nie należy do tej analizy.");
  }
  const userId = data.userId;
  if (path === "/api/profile") {
    await limit(env.PROFILE_LIMITER, request);
    const profile = await parseProfile(await source(`/pl/user/${userId}`), userId);
    const { visitsPath, ...publicProfile } = profile;
    const cursor: Cursor = { kind: "cursor", origin, userId, exp: session.exp, visitsPath, total: -1, page: 0, props: null };
    return { ...publicProfile, cursor: await sign(cursor, env.SESSION_SIGNING_KEY) };
  }
  await limit(env.HISTORY_LIMITER, request);
  const cursor = await verify<Cursor>(data.cursor, env.SESSION_SIGNING_KEY, "cursor", origin);
  const maxPages = configInt(env.MAX_HISTORY_PAGES, 1, 100);
  if (cursor.userId !== userId || !validVisitsPath(cursor.visitsPath, userId) ||
      !Number.isInteger(cursor.page) || cursor.page < 0 || cursor.page >= maxPages ||
      !Number.isInteger(cursor.total) || cursor.total < -1 ||
      (cursor.page === 0) !== (cursor.props === null) || (cursor.page === 0) !== (cursor.total === -1)) {
    throw new ApiError("INVALID_SESSION", 401, "Nieprawidłowy kursor historii.");
  }
  const html = cursor.page === 0
    ? await source(cursor.visitsPath)
    : await source("/pl/_components/User:Visit:History/loadMore", {
      method: "POST",
      headers: {
        "Accept": "application/vnd.live-component+html",
        "X-Requested-With": "XMLHttpRequest",
        "Content-Type": "application/x-www-form-urlencoded",
        "X-Live-Url": cursor.visitsPath,
      },
      body: new URLSearchParams({ data: JSON.stringify({ props: cursor.props, updated: {}, args: {} }) }),
    });
  const result = parseHistory(html, userId, cursor.page ? cursor.total : null);
  if (result.props.page !== cursor.page + 1) throw new ApiError("HISTORY_INCOMPLETE", 502, "Nieoczekiwana strona historii.");
  let nextCursor: string | null = null;
  if (result.hasMore && cursor.page + 1 < maxPages) {
    nextCursor = await sign({ ...cursor, page: cursor.page + 1, total: result.total, props: result.props }, env.SESSION_SIGNING_KEY);
  }
  return {
    userId, complete: result.complete, entriesCount: result.visits.length,
    declaredEntriesCount: result.total,
    uniqueRoomsCount: new Set(result.visits.map(v => v.roomId).filter(id => id !== null)).size,
    unmatchedEntriesCount: result.visits.filter(v => v.roomId === null).length,
    visits: result.visits, nextCursor,
    warnings: result.complete ? [] : [nextCursor ? "Historia jest niekompletna; pobierz kolejną stronę." : "Nie można potwierdzić kompletności historii."],
  };
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const origin = request.headers.get("Origin") ?? "";
    const allowed = env.ALLOWED_ORIGINS?.split(",").map(s => s.trim()).includes(origin) ?? false;
    const headers = new Headers({ "Cache-Control": "no-store", "Content-Type": "application/json; charset=utf-8", "Vary": "Origin" });
    if (allowed) {
      headers.set("Access-Control-Allow-Origin", origin);
      headers.set("Access-Control-Allow-Methods", "GET, POST, OPTIONS");
      headers.set("Access-Control-Allow-Headers", "Content-Type");
    }
    if (!allowed) return new Response(JSON.stringify({ error: { code: "CORS_ERROR", message: "Niedozwolone źródło żądania." } }), { status: 403, headers });
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers });
    try {
      return new Response(JSON.stringify(await handler(request, env, origin)), { headers });
    } catch (error) {
      const e = error instanceof ApiError ? error : new ApiError("INTERNAL_ERROR", 500, "Wewnętrzny błąd Workera.");
      if (e.retryAfter && /^[\x20-\x7e]{1,128}$/.test(e.retryAfter)) headers.set("Retry-After", e.retryAfter);
      return new Response(JSON.stringify({ error: { code: e.code, message: e.message } }), { status: e.status, headers });
    }
  },
};
