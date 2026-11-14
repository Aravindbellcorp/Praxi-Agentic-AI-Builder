import { NextRequest, NextResponse } from "next/server";
import { backendConfig } from "@/lib/backend-config";
import { ApiResponseSchema, SafeErrorSchema } from "@/api/contracts.generated";
import { containsSecret } from "@/api/client";
import { clientAssertion, workspaceAccount, WORKSPACE_COOKIE } from "@/lib/workspace-auth";

import {GOOGLE_ROUTE_COOKIE,GOOGLE_CALLBACK_PATH,googleRouteCookie,googleRouteAccount} from '@/lib/google-oauth-routing';

export const dynamic = "force-dynamic";
const safeId = (value: string | null) => value && /^[a-zA-Z0-9_-]{1,128}$/.test(value) ? value : null;
const cookieNames = new Set(["builder_extension_session", "builder_dev_session", "__Secure-builder_session", "__Secure-builder_login", "builder_google_oauth"]);
async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  let reference = safeId(request.headers.get("x-request-id")) || safeId(request.nextUrl.searchParams.get("request_id")) || `req_${crypto.randomUUID()}`;
  const correlation = safeId(request.headers.get("x-correlation-id")) || reference;
  const error = (code: string, message: string, status: number, retryable = false) => NextResponse.json({ request_id: reference, status,
    data: { correlation_id: correlation, error: { error_code: code, message, request_id: reference, retryable } } },
    { status, headers: { "Cache-Control": "no-store", "X-Request-ID": reference, "X-Correlation-ID": correlation } });
  const { path } = await context.params;
  if(path[0]==="ontology") return error("LEGACY_ONTOLOGY_RETIRED", "Use Business Ontology for definitions, profiling and source records.",410);
  if (!path.length || path.some((part) => part==="."||part===".."||!/^[a-zA-Z0-9_-]+$/.test(part))) return error("INVALID_ROUTE", "Use a supported API route.", 400);
  const route = path.join("/");
  const webhook = route.startsWith("webhooks/");
  const googleCallback = route === "integrations/google/callback" && request.method === "GET";
  let account = workspaceAccount(request.cookies.get(WORKSPACE_COOKIE)?.value);
  const routing=request.cookies.get(GOOGLE_ROUTE_COOKIE)?.value;
  if(googleCallback&&routing){
    const initiating=googleRouteAccount(routing,request.nextUrl.searchParams.get('state')||'');
    if(!initiating)return error('OAUTH_SESSION_INVALID','Google authorization expired. Start Connect Google again.',400);
    account=initiating;
  }else if(googleCallback&&account&&account!=='operator'){
    return error('OAUTH_SESSION_INVALID','Start Connect Google again in this workspace.',400);
  }
  const client = account && account !== 'operator' ? account : null;
  let config: ReturnType<typeof backendConfig>;
  try { config = backendConfig(account || "operator"); } catch { return error("API_CONFIGURATION_INVALID", "The server API configuration is invalid. Contact the administrator.", 503); }
  if (!account && !webhook && !googleCallback)
    return error('AUTHENTICATION_REQUIRED', 'Sign in to open the workspace.', 401);
  const origin = request.headers.get("origin");
  // NextURL rewrites loopback IPs to localhost; Host retains the actual browser origin.
  const requestOrigin = request.headers.get('host') ? `${request.nextUrl.protocol}//${request.headers.get('host')!.toLowerCase()}` : request.nextUrl.origin;
  if (!config.origins.includes(requestOrigin) || (origin && (!config.origins.includes(origin) || origin !== requestOrigin)) ||
      (!webhook && !googleCallback && request.headers.get("sec-fetch-site") === "cross-site")) return error("ORIGIN_NOT_AUTHORIZED", "This request origin is not authorized.", 403);
  if (process.env['BUILDER_ENVIRONMENT'] === 'production' && !webhook && !['GET', 'HEAD', 'OPTIONS'].includes(request.method) && !origin)
    return error("ORIGIN_NOT_AUTHORIZED", "An authorized same-origin request is required.", 403);
  const declared = request.headers.get("content-length");
  if (declared && (!/^\d+$/.test(declared) || Number(declared) > config.maxBody)) return error("REQUEST_TOO_LARGE", "The request exceeds the 2 MiB limit.", 413);
  let body: Uint8Array | undefined;
  if (request.body && !['GET', 'HEAD'].includes(request.method)) {
    const reader = request.body.getReader();
    const chunks: Uint8Array[] = [];
    let size = 0;
    try {
      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        size += chunk.value.byteLength;
        if (size > config.maxBody) { await reader.cancel(); return error("REQUEST_TOO_LARGE", "The request exceeds the 2 MiB limit.", 413); }
        chunks.push(chunk.value);
      }
    } catch { return error("INVALID_REQUEST", "The request body could not be read.", 400); }
    body = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) { body.set(chunk, offset); offset += chunk.byteLength; }
    // Webhook signatures cover exact bytes; never parse or rewrite them.
    if (!webhook && request.headers.get('content-type')?.includes('application/json')) {
      try {
        const parsed = JSON.parse(new TextDecoder().decode(body)) as { request_id?: unknown };
        if (parsed && typeof parsed.request_id === 'string') reference = safeId(parsed.request_id) || reference;
      } catch { return error("INVALID_REQUEST", "The request must contain valid JSON.", 400); }
    }
  }
  const controller = new AbortController();
  const abort = () => controller.abort();
  request.signal.addEventListener('abort', abort, { once: true });
  const timeout = setTimeout(abort, (route === 'workflows/plan' || route === 'business-ontology/v1/action-plans' || /^business-ontology\/v1\/cases\/[^/]+\/(drive|adaptive(?:\/revise)?)$/.test(route)) ? config.plannerTimeout : /^runs\/[^/]+\/reconcile-sheet$/.test(route) ? 130_000 : route.startsWith('data-operations/') ? 125_000 : (route.startsWith('data-queries/') || route === 'knowledge-graph/records') ? 65_000 : config.normalTimeout);
  let streaming = false;
  const cleanup = () => { clearTimeout(timeout); request.signal.removeEventListener('abort', abort); };
  try {
    const url = new URL(path.map(encodeURIComponent).join('/') + request.nextUrl.search, config.upstream);
    const headers = new Headers({ 'x-request-id': reference, 'x-correlation-id': correlation });
    if (client) headers.set('x-builder-client-assertion', clientAssertion(client));
    for (const key of ['content-type', 'accept', 'last-event-id', 'origin', 'sec-fetch-site', 'x-builder-signature', 'x-builder-timestamp',
      'x-hub-signature-256', 'x-slack-signature', 'x-slack-request-timestamp']) {
      const value = request.headers.get(key);
      if (value) headers.set(key, value);
    }
    if ((route === 'data-queries/jobs' || route === 'data-operations/prepare' || (route.startsWith('data-operations/') && route.endsWith('/recover'))) && request.method === 'POST') {
      const key = request.headers.get('idempotency-key');
      if (key) headers.set('idempotency-key', key);
    }
    const cookies = request.cookies.getAll().filter((cookie) => cookieNames.has(cookie.name) && (!client || cookie.name === "builder_google_oauth"));
    if (cookies.length) headers.set('cookie', cookies.map((c) => `${c.name}=${c.value}`).join('; '));
    const response = await fetch(url, { method: request.method, headers, cache: 'no-store', redirect: 'manual', signal: controller.signal,
      ...(body ? { body: body as BodyInit } : {}) });
    if (client && response.headers.get('x-builder-client') !== client)
      return error('CLIENT_BACKEND_MISMATCH', 'The configured backend does not serve this client.', 503);
    const resultHeaders = new Headers({ 'Cache-Control': 'no-store', 'X-Request-ID': reference, 'X-Correlation-ID': correlation });
    for (const cookie of response.headers.getSetCookie()) {
      const name = cookie.split('=', 1)[0];
      if (name && cookieNames.has(name) && (!client || name === "builder_google_oauth")) resultHeaders.append('set-cookie', cookie);
    }
    if ([302, 303].includes(response.status) && ['auth/login', 'auth/callback', 'integrations/google/callback'].includes(route)) {
      const location = response.headers.get('location');
      if (!location) return error('API_INVALID_CONTRACT', 'The login response is invalid.', 502);
      const target = new URL(location);
      if (!(route === 'auth/login' && target.origin === 'https://accounts.google.com' && target.pathname === '/o/oauth2/v2/auth') &&
          !(route === 'auth/callback' && config.origins.includes(target.origin) && target.pathname === '/app') &&
          !(googleCallback && (config.origins.includes(target.origin) || target.origin === config.googleReturnOrigin) && target.pathname === '/app/integrations' && ['connected','cancelled','expired','account_mismatch','failed'].includes(target.searchParams.get('google') || ''))) return error('API_INVALID_CONTRACT', 'The login destination is invalid.', 502);
      if(googleCallback)resultHeaders.append('set-cookie',`${GOOGLE_ROUTE_COOKIE}=; Path=${GOOGLE_CALLBACK_PATH}; Max-Age=0; HttpOnly; SameSite=Lax${target.protocol==='https:'?'; Secure':''}`);
      resultHeaders.set('location', location);
      resultHeaders.set('Referrer-Policy', 'no-referrer');
      return new NextResponse(null, { status: response.status, headers: resultHeaders });
    }
    if (response.headers.get('content-type')?.includes('text/event-stream')) {
      if (!response.ok || !response.body) return error('API_INVALID_CONTRACT', 'The event stream response is invalid.', 502);
      streaming = true;
      resultHeaders.set('Content-Type', 'text/event-stream');
      resultHeaders.set('X-Accel-Buffering', 'no');
      const reader = response.body.getReader();
      // Deadline bounds establishing the stream; disconnect/cancel ends the live body.
      clearTimeout(timeout);
      return new NextResponse(new ReadableStream({
        async pull(stream) {
          try { const chunk = await reader.read(); if (chunk.done) { cleanup(); stream.close(); } else stream.enqueue(chunk.value); }
          catch (failure) { cleanup(); stream.error(failure); }
        },
        async cancel() { controller.abort(); cleanup(); await reader.cancel(); },
      }), { status: response.status, headers: resultHeaders });
    }
    let raw: unknown;
    try { raw = await response.json(); } catch {
      if (controller.signal.aborted) throw new Error('aborted');
      return error('API_MALFORMED_JSON', 'The backend returned malformed JSON.', 502);
    }
    // Google's signed webhook verification challenge is intentionally not a Builder envelope.
    if (webhook && response.ok && raw && typeof raw === 'object' && Object.keys(raw).length === 1 && 'challenge' in raw && typeof raw.challenge === 'string')
      return NextResponse.json(raw, { status: response.status, headers: resultHeaders });
    const parsed = ApiResponseSchema.safeParse(raw);
    if (!parsed.success || parsed.data.status !== response.status || containsSecret(raw)) {
      if (response.status === 404 && response.headers.get('x-builder-service') !== 'workflow-api') {
        let builder = false;
        if (route !== 'session') {
          const identity = await fetch(new URL('session', config.upstream), { headers, cache: 'no-store', redirect: 'manual', signal: controller.signal });
          builder = identity.headers.get('x-builder-service') === 'workflow-api';
          if (!builder) { try { builder = ApiResponseSchema.safeParse(await identity.json()).success; } catch { /* Not a Builder envelope. */ } }
        }
        return error(builder ? 'API_ROUTE_UNAVAILABLE' : 'API_WRONG_SERVICE', builder ? 'This route is unavailable on the configured Builder backend.' : 'The configured upstream is not the Builder API. Check its service and port.', 503, true);
      }
      return error('API_INVALID_CONTRACT', 'The backend response does not match the API contract.', 502);
    }
    if (!response.ok) {
      const data = parsed.data.data;
      if (!SafeErrorSchema.safeParse(data && !Array.isArray(data) ? data['error'] : null).success) return error('API_INVALID_CONTRACT', 'The backend returned an invalid error contract.', 502);
    }
    if(response.ok&&request.method==='POST'&&/^integrations\/google\/(?:authorize|connections\/[^/]+\/authorize)$/.test(route)&&account){
      const data=parsed.data.data;
      const destination=data&&!Array.isArray(data)&&typeof data['authorization_url']==='string'?new URL(data['authorization_url']):null;
      if(!destination||destination.origin!=='https://accounts.google.com'||destination.pathname!=='/o/oauth2/v2/auth')return error('API_INVALID_CONTRACT','Invalid Google authorization destination.',502);
      const callback=new URL(destination.searchParams.get('redirect_uri')||'');
      if(callback.pathname!==GOOGLE_CALLBACK_PATH||!(config.origins.includes(callback.origin)||callback.origin===config.googleReturnOrigin))return error('API_INVALID_CONTRACT','Invalid Google callback destination.',502);
      const value=googleRouteCookie(account,destination.searchParams.get('state')||'');
      resultHeaders.append('set-cookie',`${GOOGLE_ROUTE_COOKIE}=${value}; Path=${GOOGLE_CALLBACK_PATH}; Max-Age=600; HttpOnly; SameSite=Lax${callback.protocol==='https:'?'; Secure':''}`);
    }
    resultHeaders.set('X-Request-ID', parsed.data.request_id);
    return NextResponse.json(raw, { status: response.status, headers: resultHeaders });
  } catch {
    if (controller.signal.aborted) return error('API_TIMEOUT', 'The API request timed out. Check the current state before retrying an action.', 504, request.method === 'GET');
    return error('API_UNAVAILABLE', 'The workflow backend cannot be reached. Check its service and configured port.', 503, request.method === 'GET');
  } finally { if (!streaming) cleanup(); }
}
export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const DELETE = proxy;
