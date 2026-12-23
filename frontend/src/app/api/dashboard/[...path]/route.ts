import { tenantSlug } from "@/lib/routes";
import { dashboardRoutes, type DashboardRoute } from "@/lib/routes";

const LOOPBACK = /^(127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?$/;
const MAX_BODY = 512 * 1024;
const PRIVATE_HEADERS = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" };
type Context = { params: Promise<{ path: string[]; slug?: string }> };

function reject(detail: string, status: number) {
  return Response.json({ detail }, { status, headers: PRIVATE_HEADERS });
}

async function readBody(request: Request) {
  const reader = request.body?.getReader();
  const body = new Uint8Array(MAX_BODY);
  let length = 0;
  while (reader) {
    const { done, value } = await reader.read();
    if (done) break;
    if (length + value.length > body.length) {
      await reader.cancel();
      return null;
    }
    body.set(value, length);
    length += value.length;
  }
  return body.subarray(0, length);
}

async function proxy(request: Request, { params }: Context) {
  const host = request.headers.get("host") ?? "";
  const origin = request.headers.get("origin");
  const fetchSite = request.headers.get("sec-fetch-site");
  const readOnly = request.method === "GET";
  if (!LOOPBACK.test(host) || (fetchSite && !["same-origin", "none"].includes(fetchSite)) ||
      (origin !== null && origin !== "http://" + host) || (!readOnly && origin === null)) {
    return reject("Origem inválida.", 403);
  }
  const { path, slug } = await params;
  if (slug !== undefined && !tenantSlug.test(slug)) return new Response(null, { status: 404 });
  const prefix = slug === undefined ? "" : "/t/" + slug;
  const route = path.join("/");
  if (!Object.hasOwn(dashboardRoutes, route)) return reject("Recurso indisponível.", 404);
  const methods: readonly string[] = dashboardRoutes[route as DashboardRoute];
  if (!methods.includes(request.method)) return reject("Método indisponível.", 405);

  try {
    const backend = new URL(process.env.ATENDEFLOW_BACKEND_URL ?? "http://127.0.0.1:8000");
    if (backend.protocol !== "http:" || !LOOPBACK.test(backend.host) || backend.username ||
        backend.password || backend.pathname !== "/" || backend.search || backend.hash) {
      return reject("A URL do serviço local é inválida.", 503);
    }
    const target = new URL(prefix + "/api/" + route, backend);
    const headers = new Headers({ Accept: "application/json" });
    const authorization = request.headers.get("authorization");
    if (authorization) headers.set("Authorization", authorization);
    if (origin) headers.set("Origin", backend.origin);
    let body: Uint8Array<ArrayBuffer> | undefined;
    if (!readOnly) {
      if (request.headers.get("content-type")?.split(";")[0]?.trim() !== "application/json") {
        return reject("Envie os dados no formato JSON.", 415);
      }
      const input = await readBody(request);
      if (!input) return reject("A solicitação excede o tamanho permitido.", 413);
      headers.set("Content-Type", "application/json");
      body = input;
    }
    const upstream = await fetch(target, {
      method: request.method, headers, body, redirect: "error", cache: "no-store",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(route === "chat" ? 300_000 : 30_000)]),
    });
    if (upstream.status !== 204 && !upstream.headers.get("content-type")?.includes("application/json")) {
      await upstream.body?.cancel();
      return reject("Resposta inválida do serviço local.", 502);
    }
    return new Response(upstream.body, {
      status: upstream.status,
      headers: { ...PRIVATE_HEADERS, ...(upstream.status === 204 ? {} : { "Content-Type": "application/json" }) },
    });
  } catch {
    return reject("Não foi possível conectar ao serviço local.", 502);
  }
}

export { proxy as GET, proxy as POST, proxy as PUT };
