import test from 'node:test';
import assert from 'node:assert/strict';
import {handle,validateEvent} from '../cloud/worker/gateway.mjs';

const origin='https://gateway.example.test', db='https://project.supabase.co', consent='https://consent.example.test';
const client='11111111-1111-4111-8111-111111111111',uid='22222222-2222-4222-8222-222222222222';
const allowed={limit:async()=>({success:true})};
const env={PUBLIC_ORIGIN:origin,SUPABASE_URL:db,SUPABASE_PUBLISHABLE_KEY:'sb_publishable_TEST_ONLY',MC_GATEWAY_KEY:'A'.repeat(43),CONSENT_ORIGIN:consent,MCP_ORIGINS:'["https://chatgpt.com"]',OAUTH_CLIENTS:JSON.stringify({[client]:'chatgpt'}),IP_LIMIT:allowed,CREDENTIAL_LIMIT:allowed};
const encode=o=>Buffer.from(JSON.stringify(o)).toString('base64url');
const jwt=overrides=>encode({alg:'test'})+'.'+encode({sub:uid,iss:db+'/auth/v1',aud:'authenticated',role:'authenticated',is_anonymous:false,exp:Math.floor(Date.now()/1000)+3600,client_id:client,mc_resource:origin+'/mcp',...overrides})+'.test';
const event={event_id:'event1',platform:'chatgpt',office:{project:'demo',session:'chatgpt-demo',agents:[{id:'a',name:'Agent',status:'working',activity:'Testing'}]}};
const reader='mc1.'+'a'.repeat(24)+'.'+'B'.repeat(43);
const req=(path,method='GET',token,body,extra={})=>new Request(origin+path,{method,headers:{...(token?{Authorization:'Bearer '+token}:{}),...(body!==undefined?{'Content-Type':'application/json'}:{}),...extra},body:body===undefined?undefined:JSON.stringify(body)});
const call=(e=event)=>({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:'sync_office',arguments:e}});
const res=(o,status=200)=>new Response(JSON.stringify(o),{status,headers:{'Content-Type':'application/json'}});

test('gateway, protocol and authorization boundaries',async t=>{
  const original=globalThis.fetch;const seen=[];let authOK=true;
  globalThis.fetch=async(url,opts)=>{seen.push({url,opts});if(url.endsWith('/auth/v1/user'))return authOK?res({id:uid}):res({},401);if(url.endsWith('mc_append'))return res({event_id:'event1',seq:1,duplicate:false});if(url.endsWith('mc_read'))return res({tenant_id:uid.replaceAll('-',''),events:[],next_after:0});if(url.endsWith('mc_issue_reader'))return res({reader_token:reader,tenant_id:uid.replaceAll('-','')});if(url.endsWith('mc_revoke_reader'))return res(true);if(url.endsWith('mc_profile'))return res({member:true,admin:false});if(url.endsWith('mc_join'))return res({member:true});if(url.endsWith('mc_pair'))return res({code:'C'.repeat(43)});if(url.endsWith('mc_pair_exchange'))return res({reader_token:reader,tenant_id:uid.replaceAll('-',''),token_id:'a'.repeat(24)});if(url.endsWith('mc_reader_logout'))return res(true);if(url.endsWith('mc_leave'))return res(true);if(url.endsWith('mc_send_message'))return res({ok:true,id:'1'.repeat(32)});if(url.endsWith('mc_message_status'))return res({messages:[]});if(url.endsWith('mc_inbox'))return res({messages:[]});if(url.endsWith('mc_reply'))return res({ok:true});if(url.endsWith('mc_admin'))return res({members:[],invites:[]});throw Error('unexpected');};
  try{
    await t.test('public metadata and unauthenticated challenge',async()=>{let r=await handle(req('/.well-known/oauth-protected-resource/mcp'),env);assert.equal(r.status,200);assert.equal((await r.json()).resource,origin+'/mcp');r=await handle(req('/mcp','POST',undefined,call()),env);assert.equal(r.status,401);assert.match(r.headers.get('WWW-Authenticate'),/oauth-protected-resource\/mcp/);assert.equal(seen.length,0);});
    await t.test('invalid signature rejected by Auth; no DB call',async()=>{authOK=false;const r=await handle(req('/mcp','POST',jwt(),call()),env);assert.equal(r.status,401);assert.equal(seen.at(-1).url,db+'/auth/v1/user');authOK=true;});
    await t.test('wrong resource, audience, client and anonymous tokens refused',async()=>{for(const c of [{mc_resource:'https://wrong.test/mcp'},{aud:'wrong'},{client_id:'unknown'},{is_anonymous:true},{exp:1}]){const r=await handle(req('/mcp','POST',jwt(c),call()),env);assert.ok([401,403].includes(r.status));assert.ok(seen.at(-1).url.endsWith('/user'));}});
    await t.test('single-item audience array from the auth hook accepted; others refused',async()=>{const base={client_id:null,mc_first_party:true,mc_resource:null};let r=await handle(req('/v1/reader','POST',jwt({...base,aud:['authenticated']}),undefined,{Origin:consent}),env);assert.equal(r.status,201);for(const aud of [[],['other'],['authenticated','other'],[['authenticated']],null]){r=await handle(req('/v1/reader','POST',jwt({...base,aud}),undefined,{Origin:consent}),env);assert.equal(r.status,401);}});
    await t.test('valid write uses user Bearer token and server-side gateway secret, no tenant input',async()=>{const token=jwt();const r=await handle(req('/mcp','POST',token,call()),env);assert.equal(r.status,200);assert.equal((await r.json()).result.structuredContent.seq,1);const sent=seen.at(-1);assert.ok(sent.url.endsWith('mc_append'));assert.equal(sent.opts.headers.Authorization,'Bearer '+token);assert.deepEqual(Object.keys(JSON.parse(sent.opts.body)).sort(),['p_event','p_gateway']);});
    await t.test('notification never writes; cross-platform and bad payload rejected',async()=>{const count=()=>seen.filter(x=>x.url.endsWith('mc_append')).length;const before=count();let r=await handle(req('/mcp','POST',jwt(),{jsonrpc:'2.0',method:'tools/call',params:call().params}),env);assert.equal(r.status,400);for(const e of [{...event,platform:'claude'},{...event,tenant_id:'fake'},{...event,office:{...event.office,agents:[{...event.office.agents[0],parent:'a'}]}}]){r=await handle(req('/mcp','POST',jwt(),call(e)),env);assert.equal((await r.json()).result.isError,true);}assert.equal(count(),before);});
    await t.test('reader scope separate and cursor checked',async()=>{let r=await handle(req('/v1/events?after=0&limit=1','GET',reader),env);assert.equal(r.status,200);assert.equal(seen.at(-1).opts.headers.Authorization,undefined);assert.equal(JSON.parse(seen.at(-1).opts.body).p_token,reader);r=await handle(req('/v1/events?after=0&after=1','GET',reader),env);assert.equal(r.status,400);r=await handle(req('/v1/events','GET',jwt()),env);assert.equal(r.status,401);});
    await t.test('first-party issue/revoke, CORS restricted',async()=>{let r=await handle(req('/v1/reader','POST',jwt()),env);assert.equal(r.status,403);const token=jwt({client_id:null,mc_first_party:true,mc_resource:null});r=await handle(req('/v1/reader','POST',token,undefined,{Origin:consent}),env);assert.equal(r.status,201);assert.equal(r.headers.get('Access-Control-Allow-Origin'),consent);assert.equal((await r.json()).reader_token,reader);r=await handle(req('/v1/reader','DELETE',token,{token_id:'a'.repeat(24)},{Origin:consent}),env);assert.equal((await r.json()).revoked,true);r=await handle(req('/v1/reader','POST',token,undefined,{Origin:'https://other.test'}),env);assert.equal(r.status,403);});
    await t.test('accounts: first-party only, portal origin only, exact arguments',async()=>{
      const first=jwt({client_id:null,mc_first_party:true,mc_resource:null}),h={Origin:consent};
      const cases=[['/v1/profile','GET',undefined,200],['/v1/join','POST',{invite:'i'.repeat(32)},200],['/v1/pair','POST',{challenge:'a'.repeat(64)},201],['/v1/admin','POST',{action:'invite',days:7,uses:5},200],['/v1/account','DELETE',undefined,200]];
      for(const [path,method,data,status] of cases){
        let r=await handle(req(path,method,first,data,h),env);assert.equal(r.status,status,path);assert.equal(r.headers.get('Access-Control-Allow-Origin'),consent);
        assert.equal(seen.at(-1).opts.headers.Authorization,'Bearer '+first);
        const n=seen.length;assert.equal((await handle(req(path,method,undefined,data,h),env)).status,401);assert.equal((await handle(req(path,method,first,data,{Origin:'https://evil.test'}),env)).status,403);assert.equal(seen.length,n);
        assert.equal((await handle(req(path,method,jwt(),data,h),env)).status,403);
        r=await handle(req(path,'OPTIONS',undefined,undefined,h),env);assert.equal(r.status,204);assert.equal(r.headers.get('Access-Control-Allow-Methods'),method);
      }
      for(const [path,data] of [['/v1/join',{invite:'x'}],['/v1/join',{invite:'i'.repeat(32),owner:uid}],['/v1/pair',{challenge:'z'}],['/v1/admin',{action:'drop'}]])assert.equal((await handle(req(path,'POST',first,data,h),env)).status,400);
      assert.equal((await handle(req('/v1/pair','GET',first,undefined,h),env)).status,404);
    });
    await t.test('messages: dashboard credential sends, assistant session reads and replies',async()=>{
      const good={id:'1'.repeat(32),source:'5'.repeat(64),conversation:'a'.repeat(64),text:'Linha 1\nLinha 2'};
      let r=await handle(req('/v1/messages','POST',reader,good),env);assert.equal(r.status,201);assert.equal(JSON.parse(seen.at(-1).opts.body).p_body,good.text);assert.equal(seen.at(-1).opts.headers.Authorization,undefined);
      for(const bad of [{...good,text:' '},{...good,text:'x'.repeat(2001)},{...good,text:'a\u0000b'},{...good,id:'x'},{...good,extra:1}])assert.equal((await handle(req('/v1/messages','POST',reader,bad),env)).status,400);
      assert.equal((await handle(req('/v1/messages','POST',jwt(),good),env)).status,401);assert.equal((await handle(req('/v1/messages','POST',reader,good,{Origin:consent}),env)).status,403);
      assert.equal((await handle(req('/v1/messages/status','POST',reader,{ids:['1'.repeat(32)]}),env)).status,200);assert.equal((await handle(req('/v1/messages/status','POST',reader,{ids:[]}),env)).status,400);
      const tool=(name,args)=>handle(req('/mcp','POST',jwt(),{jsonrpc:'2.0',id:1,method:'tools/call',params:{name,arguments:args}}),env).then(x=>x.json());
      assert.equal((await tool('read_messages',{project:'p',session:'claude-s'})).result.isError,false);assert.equal(JSON.parse(seen.at(-1).opts.body).p_platform,'chatgpt');
      assert.equal((await tool('reply_message',{message_id:'1'.repeat(32),reply:'Feito'})).result.isError,false);
      assert.equal((await tool('reply_message',{message_id:'x',reply:'Feito'})).result.isError,true);assert.equal((await tool('outra',{})).error.code,-32601);
    });
    await t.test('desktop pairing and logout never carry a user session',async()=>{
      const good={code:'C'.repeat(43),verifier:'V'.repeat(43)};let r=await handle(req('/v1/pair/exchange','POST',undefined,good),env);assert.equal(r.status,201);assert.equal((await r.json()).reader_token,reader);assert.equal(seen.at(-1).opts.headers.Authorization,undefined);
      assert.equal((await handle(req('/v1/pair/exchange','POST',undefined,{...good,verifier:'x'}),env)).status,400);
      assert.equal((await handle(req('/v1/pair/exchange','POST',undefined,good,{Origin:consent}),env)).status,403);
      r=await handle(req('/v1/session','DELETE',reader),env);assert.equal((await r.json()).revoked,true);assert.equal((await handle(req('/v1/session','DELETE',jwt()),env)).status,401);
    });
    await t.test('limiter fail closed and request limits',async()=>{let r=await handle(req('/mcp','POST',jwt(),call()),{...env,IP_LIMIT:{limit:async()=>({success:false})}});assert.equal(r.status,429);r=await handle(req('/mcp','POST',jwt(),call()),{...env,CREDENTIAL_LIMIT:undefined});assert.equal(r.status,503);r=await handle(req('/mcp','POST',jwt(),{...call(),extra:'x'.repeat(270000)}),env);assert.equal(r.status,413);});
    await t.test('upstream redirects are refused and never followed; option accepted by Workers',async()=>{assert.ok(seen.every(x=>x.opts.redirect==='manual'));const normal=globalThis.fetch;let n=0;globalThis.fetch=async()=>{n++;return new Response(null,{status:302,headers:{Location:'https://evil.test/'}});};try{for(const r of [req('/v1/events','GET',reader),req('/mcp','POST',jwt(),call())]){n=0;assert.equal((await handle(r,env)).status,502);assert.equal(n,1);}}finally{globalThis.fetch=normal;}});
  }finally{globalThis.fetch=original;}
});
test('metadata normalization accepts unicode and validates ownership references',()=>{const e=structuredClone(event);e.office.agents[0].activity='Análise 😀';assert.equal(validateEvent(e,'chatgpt').office.agents[0].activity,'Análise 😀');e.office.tasks=[{id:'t',title:'task',status:'todo',agent:'nonexistent'}];assert.throws(()=>validateEvent(e,'chatgpt'));});
