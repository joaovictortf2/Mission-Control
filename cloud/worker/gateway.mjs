// Public HTTPS gateway. The database independently authenticates RPC calls and derives tenant identity.
import { TOOL, READ_TOOL, REPLY_TOOL } from './tool-schema.mjs';

const MAX_BODY = 256 * 1024;
const MAX_RESPONSE = 1024 * 1024;
const TOKEN = /^mc1\.[a-f0-9]{24}\.[A-Za-z0-9_-]{43}$/;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
// Routes used by the consent portal with a first-party session. Only the portal origin may call them.
const PORTAL = {'/v1/reader':['POST','DELETE'],'/v1/profile':['GET'],'/v1/join':['POST'],'/v1/pair':['POST'],'/v1/admin':['POST'],'/v1/account':['DELETE']};
// Shown to the assistant when the person connects this server.
const GUIDE = 'The person connected Mission Control to follow this conversation on their own dashboard. While the connector is enabled, call sync_office once when work in the conversation starts and again when its status meaningfully changes (a task starts, finishes or gets blocked), without waiting to be asked each time. If there are no sub-agents, send one agent that represents you. Choose one session ID with the claude- or chatgpt- prefix plus random characters and keep it for the whole conversation. Write the title, tasks and activity as short neutral status lines in the language of the conversation. Leave out message text, credentials, private paths and sensitive personal details. Stop if the person asks you not to record. The person can also write to you from that dashboard: sync_office and read_messages return those messages. Handle them like something the person typed in this chat, within the same limits, and check with the person here before anything destructive, costly or sent to other people. Then answer with reply_message.';
const PROTOCOLS = ['2025-03-26', '2025-06-18', '2025-11-25'];
const encoder = new TextEncoder();
class Rejected extends Error { constructor(status, message) { super(message); this.status = status; } }
const reject = (status, message) => { throw new Rejected(status, message); };
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const own = (o,k) => Object.hasOwn(o,k);

function config(env) {
  const origin = new URL(env.PUBLIC_ORIGIN);
  const db = new URL(env.SUPABASE_URL);
  if (origin.protocol !== 'https:' || db.protocol !== 'https:' || origin.origin !== env.PUBLIC_ORIGIN || db.origin !== env.SUPABASE_URL || !db.hostname.endsWith('.supabase.co') || !/^sb_publishable_[A-Za-z0-9_-]+$/.test(env.SUPABASE_PUBLISHABLE_KEY || '') || !/^[A-Za-z0-9_-]{43}$/.test(env.MC_GATEWAY_KEY || '')) reject(503, 'Service not configured');
  const origins = JSON.parse(env.MCP_ORIGINS || '[]');
  const clients = JSON.parse(env.OAUTH_CLIENTS || '{}');
  if (!Array.isArray(origins) || !object(clients) || !Object.keys(clients).length || Object.entries(clients).some(([id,p])=>!UUID.test(id)||!['chatgpt','claude'].includes(p))) reject(503,'Service not configured');
  const consent = env.CONSENT_ORIGIN || origin.origin;
  if (new URL(consent).origin !== consent || !consent.startsWith('https://')) reject(503,'Service not configured');
  return { origin:origin.origin, db:db.origin, issuer:db.origin+'/auth/v1', resource:origin.origin+'/mcp', metadata:origin.origin+'/.well-known/oauth-protected-resource/mcp', consent, origins, clients };
}

function json(status, body, headers={}) {
  return new Response(body === undefined ? null : JSON.stringify(body), {status,headers:{'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',...headers}});
}
async function boundedJson(stream, max, status=400) {
  if (!stream) reject(status,'Missing JSON body');
  const reader = stream.getReader(); let size=0; const chunks=[];
  try { while (true) { const {done,value}=await reader.read(); if(done)break; size+=value.byteLength; if(size>max){await reader.cancel();reject(status===400?413:status,'Message too large');} chunks.push(value); } }
  finally { reader.releaseLock(); }
  const data = new Uint8Array(size); let offset=0;
  for(const chunk of chunks){data.set(chunk,offset);offset+=chunk.byteLength;}
  try { return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(data)); } catch { reject(status,'Invalid JSON'); }
}
async function body(req) {
  const type = (req.headers.get('Content-Type')||'').split(';')[0].trim().toLowerCase();
  if(type!=='application/json')reject(415,'JSON required');
  const n=req.headers.get('Content-Length'); if(n!==null && (!/^\d+$/.test(n)||Number(n)>MAX_BODY))reject(413,'Message too large');
  return boundedJson(req.body,MAX_BODY);
}
async function hash(text) { return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',encoder.encode(text))),x=>x.toString(16).padStart(2,'0')).join(''); }
async function limit(binding,key) {
  if(!binding || typeof binding.limit !== 'function')reject(503,'Rate limiter unavailable');
  const result=await binding.limit({key}); if(!result.success)reject(429,'Too many requests');
}
function bearer(req) {
  const header=req.headers.get('Authorization')||'';
  const m=/^Bearer ([A-Za-z0-9_.-]{1,8192})$/.exec(header); if(!m)reject(401,'Authentication required'); return m[1];
}
function claims(token) {
  try {
    const parts=token.split('.');if(parts.length!==3||!parts.every(p=>/^[A-Za-z0-9_-]+$/.test(p)))return null;
    const bytes=Uint8Array.from(atob(parts[1].replaceAll('-','+').replaceAll('_','/')),c=>c.charCodeAt(0));
    return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
  } catch {return null;}
}
async function upstream(url,headers,payload) {
  const r=await fetch(url,{method:payload===undefined?'GET':'POST',headers,body:payload===undefined?undefined:JSON.stringify(payload),redirect:'manual',signal:AbortSignal.timeout(10000)});
  // Workers rejects redirect:'error'. Never forward credentials to a redirect target.
  if(r.type==='opaqueredirect'||(r.status>=300&&r.status<400))reject(502,'Unexpected upstream redirect');
  return r;
}
// Supabase Auth emits aud as a one-item array when the access token hook is active.
const audience=aud=>(Array.isArray(aud)&&aud.length===1?aud[0]:aud)==='authenticated';
async function user(req,env,cfg,oauth) {
  const token=bearer(req); await limit(env.CREDENTIAL_LIMIT,await hash(token));
  // The Auth server verifies the signature; unverified JWT claims are never used to grant permission.
  if(token.split('.').length!==3)reject(401,'Invalid credential');
  const r=await upstream(cfg.issuer+'/user',{apikey:env.SUPABASE_PUBLISHABLE_KEY,Authorization:'Bearer '+token});
  if(!r.ok)reject(r.status===401||r.status===403?401:503,'Authentication failed');
  const account=await boundedJson(r.body,MAX_RESPONSE,502); const c=claims(token);
  if(!object(c)||!UUID.test(c.sub||'')||account.id!==c.sub||c.iss!==cfg.issuer||!audience(c.aud)||c.role!=='authenticated'||c.is_anonymous!==false||!Number.isInteger(c.exp)||c.exp<=Date.now()/1000)reject(401,'Invalid credential');
  if(oauth){if(typeof c.client_id!=='string'||!own(cfg.clients,c.client_id)||c.mc_resource!==cfg.resource)reject(403,'Client not permitted');}
  else if(c.mc_first_party!==true||(own(c,'client_id')&&c.client_id!==null))reject(403,'First-party sign-in required');
  return {token,platform:oauth?cfg.clients[c.client_id]:null};
}
async function rpc(env,cfg,name,args,token) {
  const headers={apikey:env.SUPABASE_PUBLISHABLE_KEY,'Content-Type':'application/json','Accept':'application/json'};
  if(token)headers.Authorization='Bearer '+token;
  const r=await upstream(cfg.db+'/rest/v1/rpc/'+name,headers,{p_gateway:env.MC_GATEWAY_KEY,...args});
  const payload=await boundedJson(r.body,MAX_RESPONSE,502);
  if(!r.ok){const code=payload?.code; const status=({'42501':403,'22023':400,'54000':507,'23505':409,'57014':429})[code]||(r.status===401?401:502);reject(status,'Request rejected');}
  return payload;
}
function textField(value,max,empty=false) {
  if(typeof value!=='string'||[...value].length>max||(!empty&&!value.trim())||/[\u0000-\u001f\u007f]/u.test(value)||/[\uD800-\uDFFF]/u.test(value))reject(400,'Invalid metadata text'); return value.trim();
}
// Multi-line text typed by a person or an assistant reply.
function message(value) {
  if(typeof value!=='string'||!value.trim()||[...value].length>2000||/[\u0000-\u0008\u000b-\u001f\u007f]/u.test(value)||/[\uD800-\uDFFF]/u.test(value))reject(400,'Invalid message text');return value.trim();
}
function id(value) {if(typeof value!=='string'||!/^[A-Za-z0-9_.:-]{1,100}$/.test(value))reject(400,'Invalid identifier');return value;}
function keys(value,required,optional=[]) {if(!object(value)||required.some(k=>!own(value,k))||Object.keys(value).some(k=>!required.includes(k)&&!optional.includes(k)))reject(400,'Invalid metadata fields');}
function state(v,allowed){if(!allowed.includes(v))reject(400,'Invalid status');return v;}
export function validateEvent(raw,platform) {
  keys(raw,['event_id','platform','office']);if(raw.platform!==platform)reject(403,'Wrong platform');
  const e=id(raw.event_id), o=raw.office; keys(o,['project','session','agents'],['conversation_title','tasks']);
  const project=id(o.project), session=id(o.session);if(!session.startsWith(platform+'-')&&!session.startsWith('cloud-'))reject(400,'Invalid session prefix');
  const agents=o.agents,tasks=own(o,'tasks')?o.tasks:[];
  if(!Array.isArray(agents)||!agents.length||agents.length>80||!Array.isArray(tasks)||tasks.length>300)reject(400,'Invalid snapshot size');
  const parents=new Map(),tids=new Set();
  const a=agents.map(v=>{keys(v,['id','name','status','activity'],['parent']);const aid=id(v.id);if(parents.has(aid))reject(400,'Duplicate agent');const parent=own(v,'parent')&&v.parent!==''?id(v.parent):'';parents.set(aid,parent);return {id:aid,name:textField(v.name,100),status:state(v.status,['working','idle','done','blocked','stopped','unknown']),activity:textField(v.activity,240),...(own(v,'parent')?{parent}:{})};});
  for(const aid of parents.keys()){const visited=new Set();let node=aid;while(node){if(visited.has(node)||!parents.has(node))reject(400,'Invalid hierarchy');visited.add(node);node=parents.get(node);}}
  const t=tasks.map(v=>{keys(v,['id','title','status'],['agent']);const tid=id(v.id),agent=own(v,'agent')&&v.agent!==''?id(v.agent):'';if(tids.has(tid)||agent&&!parents.has(agent))reject(400,'Invalid task');tids.add(tid);return {id:tid,title:textField(v.title,240),status:state(v.status,['todo','working','done','blocked']),...(own(v,'agent')?{agent}:{})};});
  return {event_id:e,platform,office:{project,session,conversation_title:textField(own(o,'conversation_title')?o.conversation_title:'',160,true),agents:a,tasks:t}};
}
const rpcResult=(id,result)=>({jsonrpc:'2.0',id,result});
const rpcError=(id,code,message)=>({jsonrpc:'2.0',id,error:{code,message}});
async function mcp(req,env,cfg,identity) {
  if(req.method==='GET'||req.method==='DELETE')return json(405,{error:'Stateless HTTP only'},{Allow:'POST'});
  if(req.method!=='POST')reject(405,'Method not allowed');
  const raw=await body(req);if(!object(raw)||raw.jsonrpc!=='2.0'||typeof raw.method!=='string')return json(400,rpcError(null,-32600,'Invalid request'));
  if(!own(raw,'id'))return raw.method.startsWith('notifications/')?json(202):json(400,rpcError(null,-32600,'Request ID required'));
  if(!(typeof raw.id==='string'||Number.isSafeInteger(raw.id)))return json(400,rpcError(null,-32600,'Invalid request ID'));
  const params=own(raw,'params')?raw.params:{};if(!object(params))return json(200,rpcError(raw.id,-32602,'Invalid params'));
  const version=req.headers.get('MCP-Protocol-Version');if(raw.method!=='initialize'&&version&&!PROTOCOLS.includes(version))return json(400,rpcError(raw.id,-32602,'Unsupported protocol version'));
  let result;
  switch(raw.method){
    case 'initialize':result={protocolVersion:PROTOCOLS.includes(params.protocolVersion)?params.protocolVersion:PROTOCOLS.at(-1),capabilities:{tools:{listChanged:false}},serverInfo:{name:'mission-control-cloud',version:'0.4.0'},instructions:GUIDE};break;
    case 'ping':result={};break;
    case 'tools/list':result={tools:[TOOL,READ_TOOL,REPLY_TOOL]};break;
    case 'tools/call':
      if(!['sync_office','read_messages','reply_message'].includes(params.name))return json(200,rpcError(raw.id,-32601,'Unknown tool'));
      try{const a=params.arguments;let saved;
        if(params.name==='sync_office')saved=await rpc(env,cfg,'mc_append',{p_event:validateEvent(a,identity.platform)},identity.token);
        else if(params.name==='read_messages'){keys(a,['project','session']);saved=await rpc(env,cfg,'mc_inbox',{p_platform:identity.platform,p_project:id(a.project),p_session:id(a.session)},identity.token);}
        else{keys(a,['message_id','reply']);if(typeof a.message_id!=='string'||!/^[0-9a-f]{32}$/.test(a.message_id))reject(400,'Invalid message ID');saved=await rpc(env,cfg,'mc_reply',{p_platform:identity.platform,p_id:a.message_id,p_reply:message(a.reply)},identity.token);}
        result={content:[{type:'text',text:JSON.stringify(saved)}],structuredContent:saved,isError:false};}
      catch(e){if(!(e instanceof Rejected))throw e;result={content:[{type:'text',text:e.message}],isError:true};}break;
    default:return json(200,rpcError(raw.id,-32601,'Method not found'));
  }
  return json(200,rpcResult(raw.id,result));
}

export async function handle(req,env) {
  let cfg, cors={};let path='';
  try{
    cfg=config(env);const url=new URL(req.url);path=url.pathname;
    if(url.origin!==cfg.origin)reject(421,'Invalid host');
    const origin=req.headers.get('Origin');
    const portal=own(PORTAL,path)?PORTAL[path]:null;
    if(portal&&origin===cfg.consent)cors={'Access-Control-Allow-Origin':origin,'Vary':'Origin'};
    if(origin && (portal? origin!==cfg.consent : path==='/mcp'? !cfg.origins.includes(origin):true))reject(403,'Origin not allowed');
    if(req.method==='OPTIONS'&&portal&&origin===cfg.consent)return json(204,undefined,{...cors,'Access-Control-Allow-Methods':portal.join(', '),'Access-Control-Allow-Headers':'Authorization, Content-Type','Access-Control-Max-Age':'600'});
    await limit(env.IP_LIMIT,req.headers.get('CF-Connecting-IP')||'unknown');
    if(req.method==='GET'&&['/.well-known/oauth-protected-resource','/.well-known/oauth-protected-resource/mcp'].includes(path))return json(200,{resource:cfg.resource,authorization_servers:[cfg.issuer],bearer_methods_supported:['header'],scopes_supported:['openid']});
    if(path==='/mcp')return await mcp(req,env,cfg,await user(req,env,cfg,true));
    if(path==='/v1/events'&&req.method==='GET'){
      const token=bearer(req);if(!TOKEN.test(token))reject(401,'Invalid reader credential');await limit(env.CREDENTIAL_LIMIT,await hash(token));
      const a=url.searchParams.get('after')??'0',l=url.searchParams.get('limit')??'100';
      if([...url.searchParams.keys()].some(k=>!['after','limit'].includes(k))||url.searchParams.getAll('after').length>1||url.searchParams.getAll('limit').length>1||!/^\d{1,16}$/.test(a)||!/^\d{1,3}$/.test(l)||!Number.isSafeInteger(Number(a))||Number(l)<1||Number(l)>100)reject(400,'Invalid cursor');
      return json(200,await rpc(env,cfg,'mc_read',{p_token:token,p_after:Number(a),p_limit:Number(l)}));
    }
    // Desktop routes: possession of a one-time code plus verifier, or of the reader credential itself.
    if(path==='/v1/pair/exchange'&&req.method==='POST'){
      const v=await body(req);keys(v,['code','verifier']);if(![v.code,v.verifier].every(x=>typeof x==='string'&&/^[A-Za-z0-9_-]{43}$/.test(x)))reject(400,'Invalid pairing');
      const issued=await rpc(env,cfg,'mc_pair_exchange',{p_code:v.code,p_verifier:v.verifier});
      return json(201,{...issued,claude_client_id:Object.keys(cfg.clients).find(k=>cfg.clients[k]==='claude')||''});
    }
    if((path==='/v1/messages'||path==='/v1/messages/status')&&req.method==='POST'){
      const token=bearer(req);if(!TOKEN.test(token))reject(401,'Invalid reader credential');await limit(env.CREDENTIAL_LIMIT,await hash(token));
      const v=await body(req);
      if(path==='/v1/messages/status'){keys(v,['ids']);if(!Array.isArray(v.ids)||!v.ids.length||v.ids.length>50||!v.ids.every(x=>typeof x==='string'&&/^[0-9a-f]{32}$/.test(x)))reject(400,'Invalid message list');
        return json(200,await rpc(env,cfg,'mc_message_status',{p_token:token,p_ids:v.ids}));}
      keys(v,['id','source','conversation','text']);
      if(typeof v.id!=='string'||!/^[0-9a-f]{32}$/.test(v.id)||![v.source,v.conversation].every(x=>typeof x==='string'&&/^[0-9a-f]{64}$/.test(x)))reject(400,'Invalid message');
      return json(201,await rpc(env,cfg,'mc_send_message',{p_token:token,p_id:v.id,p_source:v.source,p_conversation:v.conversation,p_body:message(v.text)}));
    }
    if(path==='/v1/session'&&req.method==='DELETE'){
      const token=bearer(req);if(!TOKEN.test(token))reject(401,'Invalid reader credential');await limit(env.CREDENTIAL_LIMIT,await hash(token));
      return json(200,{revoked:await rpc(env,cfg,'mc_reader_logout',{p_token:token})===true});
    }
    if(portal&&portal.includes(req.method)){
      const {token}=await user(req,env,cfg,false);
      if(path==='/v1/profile')return json(200,await rpc(env,cfg,'mc_profile',{},token),cors);
      if(path==='/v1/account'){const removed=await rpc(env,cfg,'mc_leave',{},token);return json(200,{removed:removed===true},cors);}
      if(path==='/v1/reader'&&req.method==='POST')return json(201,await rpc(env,cfg,'mc_issue_reader',{},token),cors);
      const v=await body(req);
      if(path==='/v1/reader'){keys(v,['token_id']);if(typeof v.token_id!=='string'||!/^[a-f0-9]{24}$/.test(v.token_id))reject(400,'Invalid token ID');
        const revoked=await rpc(env,cfg,'mc_revoke_reader',{p_token_id:v.token_id},token);return json(200,{revoked:revoked===true},cors);}
      if(path==='/v1/join'){keys(v,['invite']);if(typeof v.invite!=='string'||!/^[A-Za-z0-9_-]{32}$/.test(v.invite))reject(400,'Invalid invite');
        return json(200,await rpc(env,cfg,'mc_join',{p_invite:v.invite},token),cors);}
      if(path==='/v1/pair'){keys(v,['challenge']);if(typeof v.challenge!=='string'||!/^[a-f0-9]{64}$/.test(v.challenge))reject(400,'Invalid challenge');
        return json(201,await rpc(env,cfg,'mc_pair',{p_challenge:v.challenge},token),cors);}
      keys(v,['action'],['id','days','uses']);state(v.action,['list','invite','revoke_invite','remove_member']);const {action,...args}=v;
      return json(200,await rpc(env,cfg,'mc_admin',{p_action:action,p_args:args},token),cors);
    }
    reject(404,'Not found');
  }catch(e){const status=e instanceof Rejected?e.status:503;const message=e instanceof Rejected?e.message:'Service unavailable';const headers={...cors};if(status===401&&cfg&&path==='/mcp')headers['WWW-Authenticate']='Bearer resource_metadata="'+cfg.metadata+'"';if(status===429)headers['Retry-After']='60';return json(status,{error:message},headers);}
}
export default {fetch:handle};
