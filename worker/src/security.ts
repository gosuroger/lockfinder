import { ApiError, type Cursor, type Session } from "./types";

const encoder = new TextEncoder();

function base64url(bytes: Uint8Array): string {
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function unbase64url(value: string): Uint8Array {
  if (!/^[A-Za-z0-9_-]+$/.test(value)) throw new Error("invalid encoding");
  const raw = atob(value.replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

async function key(secret: string): Promise<CryptoKey> {
  if (encoder.encode(secret).length < 32) throw new ApiError("INTERNAL_ERROR", 503, "Brak poprawnej konfiguracji sesji.");
  return crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
}

export async function sign(value: Session | Cursor, secret: string): Promise<string> {
  const encoded = base64url(encoder.encode(JSON.stringify(value)));
  const signature = await crypto.subtle.sign("HMAC", await key(secret), encoder.encode(encoded));
  return `${encoded}.${base64url(new Uint8Array(signature))}`;
}

export async function verify<T extends Session | Cursor>(token: unknown, secret: string, kind: T["kind"], origin: string): Promise<T> {
  if (typeof token !== "string" || token.length > 20000) throw new ApiError("INVALID_SESSION", 401, "Nieprawidłowa lub wygasła sesja.");
  const parts = token.split(".");
  if (parts.length !== 2) throw new ApiError("INVALID_SESSION", 401, "Nieprawidłowa lub wygasła sesja.");
  let valid: boolean;
  let value: T;
  try {
    valid = await crypto.subtle.verify("HMAC", await key(secret), unbase64url(parts[1]), encoder.encode(parts[0]));
    value = JSON.parse(new TextDecoder().decode(unbase64url(parts[0]))) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError("INVALID_SESSION", 401, "Nieprawidłowa lub wygasła sesja.");
  }
  if (!valid || value.kind !== kind || value.origin !== origin || !Number.isSafeInteger(value.exp) || value.exp <= Date.now() / 1000) {
    throw new ApiError("INVALID_SESSION", 401, "Nieprawidłowa lub wygasła sesja.");
  }
  return value;
}

export function validUserId(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

export async function readJson(request: Request): Promise<Record<string, unknown>> {
  if (!request.headers.get("content-type")?.toLowerCase().startsWith("application/json")) {
    throw new ApiError("INVALID_REQUEST", 415, "Wymagany jest JSON.");
  }
  const reader = request.body?.getReader();
  if (!reader) throw new ApiError("INVALID_REQUEST", 400, "Brak danych żądania.");
  const chunks: Uint8Array[] = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 32768) {
      await reader.cancel();
      throw new ApiError("INVALID_REQUEST", 413, "Żądanie jest zbyt duże.");
    }
    chunks.push(value);
  }
  const data = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { data.set(chunk, offset); offset += chunk.length; }
  try {
    const parsed: unknown = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(data));
    if (typeof parsed === "object" && parsed !== null && !Array.isArray(parsed)) return parsed as Record<string, unknown>;
  } catch { /* malformed JSON */ }
  throw new ApiError("INVALID_REQUEST", 400, "Nieprawidłowy JSON.");
}
