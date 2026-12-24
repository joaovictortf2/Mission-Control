const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const TOKEN = /^mc1\.([0-9a-f]{24})\.[A-Za-z0-9_-]{43}$/;
const TENANT = /^[0-9a-f]{32}$/;
export const TOKEN_ID = /^[0-9a-f]{24}$/;
const PROVIDERS = new Set(["chatgpt", "claude"]);
const SCOPE_TEXT = Object.freeze({
  openid: "Identificador da conta (OpenID Connect)",
  email: "Endereço de e-mail",
  profile: "Informações básicas de perfil",
  phone: "Número de telefone",
  offline_access: "Renovação de acesso sem novo login"
});
function assert(condition) { if (!condition) throw new Error("Configuração ou resposta inválida."); }
function safeHttps(raw) {
  assert(typeof raw === "string" && raw.length > 0 && raw.length < 8192 && !/[\x00-\x20\\]/.test(raw));
  const u = new URL(raw);
  assert(u.protocol === "https:" && !u.username && !u.password && !u.hash);
  return u;
}
export function origin(raw) {
  const u = safeHttps(raw);
  assert(u.pathname === "/" && !u.search && !u.port && raw.replace(/\/$/, "") === u.origin);
  assert(!u.hostname.endsWith(".invalid") && !u.hostname.endsWith(".example") && u.hostname.includes("."));
  return u.origin;
}
export function callback(raw) {
  const u = safeHttps(raw);
  assert(!u.search && !u.port && u.pathname !== "/" && raw === u.href);
  return u.href;
}
export function validateConfig(v) {
  assert(v && typeof v === "object" && !Array.isArray(v));
  assert(Object.keys(v).filter(k=>k!=="loginProviders").sort().join(",") === "clients,gatewayOrigin,publishableKey,supabaseUrl");
  const loginProviders = v.loginProviders ?? [];
  assert(Array.isArray(loginProviders) && new Set(loginProviders).size === loginProviders.length && loginProviders.every(p=>p==="google"));
  const supabaseUrl = origin(v.supabaseUrl);
  assert(/^https:\/\/[a-z0-9]{20}\.supabase\.co$/.test(supabaseUrl));
  const gatewayOrigin = origin(v.gatewayOrigin);
  // Reject legacy JWT keys, sb_secret / service_role keys and placeholders.
  assert(typeof v.publishableKey === "string" && /^sb_publishable_[A-Za-z0-9_-]{16,100}$/.test(v.publishableKey));
  assert(Array.isArray(v.clients) && v.clients.length > 0 && v.clients.length <= 8);
  const ids = new Set(), uris = new Set();
  const clients = v.clients.map(c => {
    assert(c && Object.keys(c).sort().join(",") === "id,provider,redirectUris");
    assert(typeof c.id === "string" && UUID.test(c.id) && !ids.has(c.id.toLowerCase()));
    const id = c.id.toLowerCase(); ids.add(id);
    assert(PROVIDERS.has(c.provider));
    assert(Array.isArray(c.redirectUris) && c.redirectUris.length > 0 && c.redirectUris.length <= 8);
    const redirectUris = c.redirectUris.map(x => {
      const s = callback(x); assert(!uris.has(s)); uris.add(s); return s;
    });
    return {id, provider:c.provider, redirectUris};
  });
  return {supabaseUrl, gatewayOrigin, publishableKey: v.publishableKey, clients, loginProviders:[...loginProviders]};
}
export function authorizationId(url) {
  const u = new URL(url);
  const ids = u.searchParams.getAll("authorization_id");
  assert(ids.length <= 1);
  if (!ids.length) return null;
  assert(/^[A-Za-z0-9_-]{8,256}$/.test(ids[0]));
  return ids[0];
}
const INVITE = /^[A-Za-z0-9_-]{32}$/;
const single = (params,name) => { const all=params.getAll(name); assert(all.length<=1); return all[0] ?? null; };
export function desktopRequest(v) {
  assert(v && typeof v==="object" && Object.keys(v).sort().join(",")==="challenge,port,state");
  assert(Number.isInteger(v.port) && v.port>=1024 && v.port<=65535 && /^[A-Za-z0-9_-]{43}$/.test(v.state) && /^[0-9a-f]{64}$/.test(v.challenge));
  return {port:v.port,state:v.state,challenge:v.challenge};
}
export function inviteCode(raw) {
  // Accepts the code itself or the full link sent by the administrator.
  const text=String(raw).trim(), code=text.includes("#convite=")?text.split("#convite=").pop():text;
  assert(INVITE.test(code)); return code;
}
/** One visit has one purpose: platform consent, desktop pairing, or the account page. */
export function entry(url) {
  const u=new URL(url), q=u.searchParams, id=authorizationId(url), port=single(q,"desktop");
  let desktop=null, invite=null;
  if(port!==null){ assert(!id && /^\d{4,5}$/.test(port)); desktop=desktopRequest({port:Number(port),state:single(q,"state"),challenge:single(q,"challenge")}); }
  if(u.hash.startsWith("#convite=")) invite=inviteCode(u.hash.slice(9));
  const code=single(q,"code");
  assert(code===null || /^[A-Za-z0-9_-]{8,256}$/.test(code));
  return {authorizationId:id,desktop,invite,code,failed:q.has("error")};
}
export function restorePending(raw, now=Date.now()) {
  if(!raw) return null;
  const v=JSON.parse(raw);
  if(!(v && Number.isFinite(v.until) && v.until>now && v.until<=now+600_000)) return null;
  return {authorizationId:v.authorizationId===null?null:authorizationId("https://x.invalid/?authorization_id="+encodeURIComponent(v.authorizationId)),
    desktop:v.desktop===null?null:desktopRequest(v.desktop), invite:v.invite===null?null:inviteCode(v.invite)};
}
export function desktopRedirect(desktop, code) {
  const d=desktopRequest(desktop); assert(/^[A-Za-z0-9_-]{43}$/.test(code));
  return "http://127.0.0.1:"+d.port+"/nuvem/retorno?code="+code+"&state="+d.state;
}
export async function portalRequest(fetcher, config, accessToken, method, path, body) {
  assert(typeof accessToken==="string" && accessToken.length>20 && accessToken.length<8192 && !/\s/.test(accessToken));
  const headers={"Authorization":"Bearer "+accessToken,"Accept":"application/json"};
  const init={method,headers,credentials:"omit",redirect:"error",cache:"no-store",referrerPolicy:"no-referrer"};
  if(body!==undefined){headers["Content-Type"]="application/json";init.body=JSON.stringify(body);}
  const res=await fetcher(config.gatewayOrigin+path,init);
  if(!res.ok){const e=new Error("Operação recusada.");e.status=res.status;throw e;}
  const text=await res.text(); assert(text.length<=65536);
  const data=JSON.parse(text); assert(data && typeof data==="object" && !Array.isArray(data));
  return data;
}
export function consentDetails(data, requestId, userId, config) {
  assert(data && data.authorization_id === requestId && data.user?.id === userId);
  assert(typeof data.client?.id === "string");
  const client = config.clients.find(c=>c.id === data.client.id.toLowerCase());
  assert(client && client.redirectUris.includes(callback(data.redirect_uri)));
  assert(typeof data.scope === "string" && data.scope.length <= 512);
  const scopes = data.scope.trim().split(/\s+/).filter(Boolean);
  assert(scopes.length <= 6 && new Set(scopes).size === scopes.length);
  // Unknown scopes must be explicitly reviewed by maintainers, not silently accepted.
  assert(scopes.every(s=>Object.hasOwn(SCOPE_TEXT,s)));
  return {provider:client.provider, clientId:client.id, redirectUris:[data.redirect_uri], scopes:scopes.map(s=>({raw:s,label:SCOPE_TEXT[s]}))};
}
export function checkedRedirect(raw, allowed, outcome = "either", supabaseUrl) {
  const u = safeHttps(raw);
  assert(allowed.includes(u.origin + u.pathname));
  const params = u.searchParams;
  const fields = new Set(["code","state","error","error_description","error_uri","iss"]);
  for (const k of params.keys()) assert(fields.has(k) && params.getAll(k).length === 1);
  const success = params.has("code") && !params.has("error") && !!params.get("code");
  const denied = params.has("error") && !params.has("code") && !!params.get("error");
  assert((success || denied) && !(outcome === "approved" && !success) && !(outcome === "denied" && !denied));
  if (params.has("iss")) assert(params.get("iss") === supabaseUrl + "/auth/v1");
  return u.href;
}
export function existingConsent(data, config) {
  const redirect = checkedRedirect(data?.redirect_url,config.clients.flatMap(c=>c.redirectUris),"approved",config.supabaseUrl);
  const u = new URL(redirect);
  const client=config.clients.find(c=>c.redirectUris.includes(u.origin + u.pathname));
  assert(client);
  return {provider:client.provider, redirect};
}
export function validateReaderResponse(data) {
  assert(data && typeof data.reader_token === "string" && TOKEN.test(data.reader_token));
  assert(typeof data.tenant_id === "string" && TENANT.test(data.tenant_id));
  const tokenId=data.reader_token.match(TOKEN)[1];
  assert(data.token_id===tokenId);
  return {token: data.reader_token, tokenId};
}
export async function readerRequest(fetcher, config, accessToken, action, tokenId) {
  assert(typeof accessToken === "string" && accessToken.length > 20 && accessToken.length < 8192 && !/\s/.test(accessToken));
  assert(action === "issue" || action === "revoke");
  const headers = {"Authorization":"Bearer "+accessToken, "Accept":"application/json"};
  const init = {method:action==="issue"?"POST":"DELETE", headers, credentials:"omit",redirect:"error",cache:"no-store",referrerPolicy:"no-referrer"};
  if (action==="revoke") {
    assert(typeof tokenId === "string" && TOKEN_ID.test(tokenId));
    headers["Content-Type"]="application/json";
    init.body=JSON.stringify({token_id:tokenId});
  }
  const res=await fetcher(config.gatewayOrigin + "/v1/reader",init);
  assert(res.ok && (res.headers.get("content-type")||"").split(";")[0].trim().toLowerCase()==="application/json");
  const declared=Number(res.headers.get("content-length")||0);
  assert(Number.isFinite(declared) && declared>=0 && declared<=4096);
  // Gateway response is small and this endpoint is trusted by an exact HTTPS origin.
  const body=await res.text();
  assert(body.length<=4096);
  const data=JSON.parse(body);
  if(action==="issue") return validateReaderResponse(data);
  assert(data && typeof data.revoked==="boolean");
  return data.revoked;
}
