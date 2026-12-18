import { afterEach, describe, expect, it, vi } from "vitest";
import worker from "../src/index";
import testWorker from "../src/test-entry";
import { parseHistory } from "../src/parser";
import { sign, verify } from "../src/security";
import { source } from "../src/upstream";
import type { Env, Session } from "../src/types";

const origin = "http://localhost:5173";
const secret = "local-testing-only-0123456789-abcdefgh";
const limiter = { limit: async () => ({ success: true }) };
const env: Env = {
  ALLOWED_ORIGINS: origin, TURNSTILE_SECRET_KEY: "test-secret", SESSION_SIGNING_KEY: secret,
  MAX_HISTORY_PAGES: "2", SESSION_TTL_SECONDS: "900",
  ANALYSIS_LIMITER: limiter, PROFILE_LIMITER: limiter, HISTORY_LIMITER: limiter,
};
const props = (page: number) => JSON.stringify({ user: 12, year: null, month: null, q: "", page, "@checksum": "synthetic" }).replace(/"/g, "&quot;");
const visit = (id: string, href = "/pl/poland/pomorskie/gdansk/escape-room/a/123-fikcja") =>
  `<article id="userVisit-${id}" data-visit-year="2025"><header><a class="name" href="${href}">Pokój testowy</a><small class="room_where">Firma, Miasto</small><time>1.2.2025</time></header></article>`;
const ids = ["00000000000000000000000001", "00000000000000000000000002"];
const page = (n: number, entries: string, more = false, timeline = true) =>
  `<html>${timeline ? '<ul class="visit_timeline"><details><summary class="year_number"><p><strong>2025</strong> (2)</p></summary></details></ul>' : ""}<div data-live-name-value="User:Visit:History" data-live-props-value="${props(n)}">${entries}${more ? '<button data-live-action-param="loadMore"></button>' : ""}</div></html>`;
const call = (path: string, data?: unknown, requestOrigin = origin) => worker.fetch(new Request(`http://localhost${path}`, {
  method: data === undefined ? "GET" : "POST",
  headers: { Origin: requestOrigin, "Content-Type": "application/json", "CF-Connecting-IP": "127.0.0.1" },
  ...(data === undefined ? {} : { body: JSON.stringify(data) }),
}), env);

afterEach(() => vi.unstubAllGlobals());

describe("syntetyczny parser historii", () => {
  it("nie uznaje pierwszej strony za kompletną", () => {
    const result = parseHistory(page(1, visit(ids[0]), true), 12, null);
    expect(result.complete).toBe(false);
    expect(result.total).toBe(2);
    expect(result.visits[0]).toMatchObject({ roomId: 123, visitedAt: "2025-02-01", company: "Firma", city: "Miasto" });
  });
  it("potwierdza pełną stronę wyłącznie po zgodności z osią czasu", () => {
    expect(parseHistory(page(2, visit(ids[0]) + visit(ids[1]), false, false), 12, 2).complete).toBe(true);
    expect(parseHistory(page(2, visit(ids[0]), false, false), 12, 2).complete).toBe(false);
  });
  it("odrzuca zduplikowane wizyty i brak struktury", () => {
    expect(() => parseHistory(page(2, visit(ids[0]) + visit(ids[0]), false, false), 12, 2)).toThrow();
    expect(() => parseHistory("<html></html>", 12, null)).toThrow();
  });
  it("sumuje lata mimo zagnieżdżonych list miesięcy", () => {
    const html = page(1, visit(ids[0]) + visit(ids[1])).replace(
      '<strong>2025</strong> (2)</p></summary></details>',
      '<strong>2025</strong> (1)</p></summary><ul><li>styczeń</li></ul></details><details><summary class="year_number"><strong>2024</strong> (1)</summary></details>',
    );
    expect(parseHistory(html, 12, null).total).toBe(2);
    expect(parseHistory(html, 12, null).complete).toBe(true);
  });
  it("nie przypisuje identyfikatora linkowi zewnętrznemu", () => {
    expect(parseHistory(page(1, visit(ids[0], "https://example.com/escape-room/a/123-fikcja"), true), 12, null).visits[0].roomId).toBeNull();
  });
  it("odrzuca filtrację oraz brak jednego z liczników rocznych", () => {
    expect(() => parseHistory(page(1, visit(ids[0]), true).replace("&quot;year&quot;:null", "&quot;year&quot;:2025"), 12, null)).toThrow();
    const invalid = page(1, visit(ids[0]), true).replace("(2)", "(brak)");
    expect(() => parseHistory(invalid, 12, null)).toThrow();
  });
  it("nie tworzy daty z nieprawidłowego dnia", () => {
    const invalid = page(1, visit(ids[0]).replace("1.2.2025", "31.2.2025"), true);
    expect(parseHistory(invalid, 12, null).visits[0].visitedAt).toBeNull();
  });
  it("zachowuje odwiedziny bez odnośnika jako niedopasowane", () => {
    const noLink = visit(ids[0]).replace('<a class="name" href="/pl/poland/pomorskie/gdansk/escape-room/a/123-fikcja">Pokój testowy</a>', "");
    expect(parseHistory(page(1, noLink, true), 12, null).visits[0].roomId).toBeNull();
  });
  it("pusta historia jest kompletna tylko po potwierdzeniu pustej osi czasu", () => {
    const empty = page(1, "").replace('<details><summary class="year_number"><p><strong>2025</strong> (2)</p></summary></details>', "");
    expect(parseHistory(empty, 12, null).complete).toBe(true);
    expect(() => parseHistory(empty.replace('class="visit_timeline"', 'class="unknown"'), 12, null)).toThrow();
    expect(() => parseHistory(empty.replace("</div>", "<article data-visit-year='2025'></article></div>"), 12, null)).toThrow();
  });
});

describe("błędy Lockme", () => {
  it.each([
    [403, "SOURCE_BLOCKED", 502], [404, "PROFILE_NOT_FOUND", 404], [429, "RATE_LIMITED", 429],
    [500, "PROFILE_UNAVAILABLE", 502], [503, "PROFILE_UNAVAILABLE", 502], [302, "SOURCE_BLOCKED", 502],
  ])("mapuje HTTP %i i nie ponawia", async (status, code, expectedStatus) => {
    const mock = vi.fn(async () => new Response(null, { status, headers: { "Retry-After": "30" } }));
    vi.stubGlobal("fetch", mock);
    await expect(source("/pl/user/12")).rejects.toMatchObject({ code, status: expectedStatus });
    expect(mock).toHaveBeenCalledTimes(1);
  });
  it("przekazuje Retry-After", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 429, headers: { "Retry-After": "30" } })));
    await expect(source("/pl/user/12")).rejects.toMatchObject({ retryAfter: "30" });
  });
  it("przerywa zbyt dużą odpowiedź", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("x".repeat(2_000_001))));
    await expect(source("/pl/user/12")).rejects.toMatchObject({ code: "HISTORY_INCOMPLETE" });
  });
});

describe("sesje i API", () => {
  it("test w chmurze wymaga dodatkowego sekretu dla każdego żądania", async () => {
    const gate = "a".repeat(64);
    const testEnv = { ...env, TEST_GATE_SECRET: gate };
    const req = (auth?: string) => new Request("https://example.test/api/health", {
      headers: { Origin: origin, ...(auth ? { Authorization: auth } : {}) },
    });
    expect((await testWorker.fetch(req(), testEnv)).status).toBe(404);
    expect((await testWorker.fetch(req(`Bearer ${"b".repeat(64)}`), testEnv)).status).toBe(404);
    expect((await testWorker.fetch(req(`Bearer ${gate}`), { ...testEnv, TEST_GATE_SECRET: "" })).status).toBe(404);
    expect((await testWorker.fetch(req(`Bearer ${gate}`), testEnv)).status).toBe(200);
  });
  it("odrzuca zmanipulowany lub wygasły podpis", async () => {
    const session: Session = { kind: "session", origin, ids: [12], exp: Math.floor(Date.now() / 1000) + 60 };
    const token = await sign(session, secret);
    expect(await verify(token, secret, "session", origin)).toEqual(session);
    await expect(verify(token + "x", secret, "session", origin)).rejects.toThrow();
    await expect(verify(token, secret, "session", "http://wrong.example")).rejects.toThrow();
    await expect(verify(await sign({ ...session, exp: 1 }, secret), secret, "session", origin)).rejects.toThrow();
  });
  it("egzekwuje CORS i no-store", async () => {
    const denied = await call("/api/health", undefined, "https://example.org");
    expect(denied.status).toBe(403);
    expect(denied.headers.get("cache-control")).toBe("no-store");
    expect((await call("/api/health")).status).toBe(200);
  });
  it("odrzuca token Turnstile przed zapytaniem do Lockme", async () => {
    const fetch = vi.fn(async () => Response.json({ success: false }));
    vi.stubGlobal("fetch", fetch);
    expect((await call("/api/session", { userIds: [12], turnstileToken: "fake" })).status).toBe(403);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(String(fetch.mock.calls[0]?.[0])).toContain("challenges.cloudflare.com");
  });
  it("ogranicza grupę i nie kontaktuje się wtedy ze źródłem", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    expect((await call("/api/session", { userIds: [12, 12], turnstileToken: "fake" })).status).toBe(400);
    expect(fetch).not.toHaveBeenCalled();
  });
  it("odrzuca zbyt duże żądania przed kontaktem z zewnętrznym serwisem", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    expect((await call("/api/session", { userIds: [12], turnstileToken: "x".repeat(33000) })).status).toBe(413);
    expect(fetch).not.toHaveBeenCalled();
  });
  it("weryfikuje ograniczenie żądań przed Turnstile", async () => {
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);
    const blocked = { ...env, ANALYSIS_LIMITER: { limit: async () => ({ success: false }) } };
    const response = await worker.fetch(new Request("http://localhost/api/session", {
      method: "POST", headers: { Origin: origin, "Content-Type": "application/json", "CF-Connecting-IP": "127.0.0.1" },
      body: JSON.stringify({ userIds: [12], turnstileToken: "fake" }),
    }), blocked);
    expect(response.status).toBe(429);
    expect(fetch).not.toHaveBeenCalled();
  });
  it("pobiera strony tylko dla użytkownika z podpisanej sesji i kursora", async () => {
    const exp = Math.floor(Date.now() / 1000) + 300;
    const sessionToken = await sign({ kind: "session", origin, ids: [12], exp }, secret);
    const cursor = await sign({ kind: "cursor", origin, userId: 12, exp, visitsPath: "/pl/user/12/test/visits", total: -1, page: 0, props: null }, secret);
    const fetch = vi.fn(async () => new Response(page(1, visit(ids[0]), true), { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    const response = await call("/api/visits", { userId: 12, sessionToken, cursor });
    const result = await response.json() as { complete: boolean; nextCursor: string };
    expect(response.status).toBe(200);
    expect(result.complete).toBe(false);
    expect(result.nextCursor).toBeTruthy();
    expect(String(fetch.mock.calls[0]?.[0])).toBe("https://lock.me/pl/user/12/test/visits");
    expect((await call("/api/visits", { userId: 13, sessionToken, cursor })).status).toBe(400);
  });
  it("przekazuje niemodyfikowane propsy i potwierdza drugą stronę", async () => {
    const exp = Math.floor(Date.now() / 1000) + 300;
    const sessionToken = await sign({ kind: "session", origin, ids: [12], exp }, secret);
    const cursor = await sign({ kind: "cursor", origin, userId: 12, exp, visitsPath: "/pl/user/12/test/visits", total: -1, page: 0, props: null }, secret);
    const fetch = vi.fn()
      .mockResolvedValueOnce(new Response(page(1, visit(ids[0]), true)))
      .mockResolvedValueOnce(new Response(page(2, visit(ids[0]) + visit(ids[1]), false, false)));
    vi.stubGlobal("fetch", fetch);
    const first = await (await call("/api/visits", { userId: 12, sessionToken, cursor })).json() as { nextCursor: string };
    const response = await call("/api/visits", { userId: 12, sessionToken, cursor: first.nextCursor });
    const result = await response.json() as { complete: boolean; entriesCount: number; uniqueRoomsCount: number; nextCursor: null };
    expect(result).toMatchObject({ complete: true, entriesCount: 2, uniqueRoomsCount: 1, nextCursor: null });
    expect(String(fetch.mock.calls[1][0])).toBe("https://lock.me/pl/_components/User:Visit:History/loadMore");
    const body = fetch.mock.calls[1][1].body as URLSearchParams;
    expect(JSON.parse(body.get("data")!).props).toEqual({ user: 12, year: null, month: null, q: "", page: 1, "@checksum": "synthetic" });
  });
});
