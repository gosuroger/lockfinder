import worker from "./index";
import type { Env } from "./types";

interface TestEnv extends Env {
  TEST_GATE_SECRET: string;
}

export default {
  async fetch(request: Request, env: TestEnv): Promise<Response> {
    const secret = env.TEST_GATE_SECRET;
    const provided = request.headers.get("Authorization");
    if (typeof secret !== "string" || !/^[a-f0-9]{64}$/.test(secret) ||
        typeof provided !== "string" || !/^Bearer [a-f0-9]{64}$/.test(provided)) {
      return new Response(null, { status: 404, headers: { "Cache-Control": "no-store" } });
    }
    const encoder = new TextEncoder();
    const key = await crypto.subtle.importKey("raw", encoder.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
    const signature = await crypto.subtle.sign("HMAC", key, encoder.encode("lockfinder-cloud-test"));
    const candidate = await crypto.subtle.importKey("raw", encoder.encode(provided.slice(7)), { name: "HMAC", hash: "SHA-256" }, false, ["verify"]);
    if (!await crypto.subtle.verify("HMAC", candidate, signature, encoder.encode("lockfinder-cloud-test"))) {
      return new Response(null, { status: 404, headers: { "Cache-Control": "no-store" } });
    }
    return worker.fetch(request, env);
  },
};
