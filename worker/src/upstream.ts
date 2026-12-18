import { ApiError } from "./types";

const BASE = "https://lock.me";

export function validVisitsPath(path: string, userId: number): boolean {
  return new RegExp(`^/pl/user/${userId}/[a-zA-Z0-9-]+/visits/?$`).test(path);
}

export async function source(path: string, init: RequestInit = {}): Promise<string> {
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      ...init,
      redirect: "manual",
      signal: AbortSignal.timeout(15000),
      headers: { "User-Agent": "LockFinder-worker/0.1 (private non-commercial)", "Accept-Language": "pl-PL,pl;q=0.9", ...init.headers },
    });
  } catch (error) {
    if (error instanceof Error && (error.name === "TimeoutError" || error.name === "AbortError")) {
      throw new ApiError("SOURCE_TIMEOUT", 504, "Przekroczono czas oczekiwania na Lockme.");
    }
    throw new ApiError("PROFILE_UNAVAILABLE", 502, "Nie udało się połączyć z Lockme.");
  }
  if (response.status === 404) throw new ApiError("PROFILE_NOT_FOUND", 404, "Nie znaleziono profilu lub historii.");
  if (response.status === 429) {
    const retry = response.headers.get("Retry-After") ?? undefined;
    throw new ApiError("RATE_LIMITED", 429, "Lockme ogranicza liczbę zapytań.", retry);
  }
  if (response.status === 403 || (response.status >= 300 && response.status < 400)) {
    throw new ApiError("SOURCE_BLOCKED", 502, "Lockme odrzuciło żądanie lub zwróciło przekierowanie.");
  }
  if (!response.ok) throw new ApiError("PROFILE_UNAVAILABLE", 502, "Lockme jest chwilowo niedostępne.");
  if (Number(response.headers.get("content-length")) > 2_000_000) throw new ApiError("HISTORY_INCOMPLETE", 502, "Odpowiedź Lockme jest zbyt duża.");
  const reader = response.body?.getReader();
  if (!reader) throw new ApiError("PARSER_ERROR", 502, "Pusta odpowiedź Lockme.");
  const chunks: Uint8Array[] = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 2_000_000) { await reader.cancel(); throw new ApiError("HISTORY_INCOMPLETE", 502, "Odpowiedź Lockme jest zbyt duża."); }
    chunks.push(value);
  }
  const decoder = new TextDecoder();
  return chunks.map((chunk, index) => decoder.decode(chunk, { stream: index < chunks.length - 1 })).join("");
}
