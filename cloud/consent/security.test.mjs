import test from "node:test";
import assert from "node:assert/strict";
import {authorizationId,callback,checkedRedirect,consentDetails,existingConsent,readerRequest,validateConfig,validateReaderResponse} from "./security.mjs";
const id="11111111-1111-4111-8111-111111111111";
const other="22222222-2222-4222-8222-222222222222";
const user="33333333-3333-4333-8333-333333333333";
const callback1="https://platform.example.test/oauth/return";
const callback2="https://other.example.test/oauth/return";
const configData=()=>({
  supabaseUrl:"https://abcdefghijklmnopqrst.supabase.co",
  publishableKey:"sb_publishable_"+ "A".repeat(30),
  gatewayOrigin:"https://gateway.example.test",
  clients:[{id,provider:"chatgpt",redirectUris:[callback1]},{id:other,provider:"claude",redirectUris:[callback2]}]
});
const config=validateConfig(configData());
const requestId="FAKE-request-1234";
const details=()=>({authorization_id:requestId,client:{id,name:"Untrusted name",logo_uri:"https://evil.test/pixel"},user:{id:user,email:"unused@test.invalid"},redirect_uri:callback1,scope:"openid email profile"});
test("public-only, bound deployment settings",()=>{
 assert.equal(config.clients.length,2);
 for(const [key,value] of [["publishableKey","sb_secret_"+ "a".repeat(30)],["publishableKey","eyJhbGciOiJIUzI1NiJ9.fake.fake"],["gatewayOrigin","http://gateway.test"],["gatewayOrigin","https://gateway.test/path"],["gatewayOrigin","https://gateway.test:8443"],["gatewayOrigin","https://user@gateway.test"],["supabaseUrl","https://supabase.co.evil.test"],["clients",[]],["clients",[{id,provider:"codex",redirectUris:[callback1]}]]]){
   assert.throws(()=>validateConfig({...configData(),[key]:value}),key);
 }
 assert.throws(()=>validateConfig({...configData(),secret:"bad"}));
 const altered=configData();altered.clients[1].redirectUris=[callback1];assert.throws(()=>validateConfig(altered));
});
test("authorization ID is bounded and unambiguous",()=>{
 assert.equal(authorizationId("https://x.test/consent?authorization_id="+requestId),requestId);
 assert.equal(authorizationId("https://x.test/consent"),null);
 for(const url of ["https://x.test/?authorization_id=a","https://x.test/?authorization_id=%2Fetc%2Fpasswd","https://x.test/?authorization_id="+requestId+"&authorization_id="+requestId]){
   assert.throws(()=>authorizationId(url));
 }
});
test("consent matches user, pending request, client, exact URI, identity scopes",()=>{
 const d=consentDetails(details(),requestId,user,config);
 assert.equal(d.provider,"chatgpt");
 assert.deepEqual(d.scopes.map(s=>s.raw),["openid","email","profile"]);
 assert.deepEqual(d.redirectUris,[callback1]);
 assert.throws(()=>consentDetails(details(),"different",user,config));
 assert.throws(()=>consentDetails(details(),requestId,other,config));
 assert.throws(()=>consentDetails({...details(),client:{id:other}},requestId,user,config));
 assert.throws(()=>consentDetails({...details(),scope:"openid future_admin"},requestId,user,config));
 assert.throws(()=>consentDetails({...details(),scope:"openid openid"},requestId,user,config));
 assert.throws(()=>consentDetails({...details(),redirect_uri:callback1+"?other=1"},requestId,user,config));
});
test("redirect must go to the configured callback and carry exactly one OAuth result",()=>{
 const approved=callback1+"?code=opaque&state=opaque";
 const denied=callback1+"?error=access_denied&state=opaque";
 assert.equal(checkedRedirect(approved,[callback1],"approved",config.supabaseUrl),approved);
 assert.equal(checkedRedirect(denied,[callback1],"denied",config.supabaseUrl),denied);
 for(const url of [
   callback2+"?code=opaque",callback1+"?code=opaque&code=wrong",callback1+"?code=x&error=no",
   callback1+"?unknown=token&code=opaque",callback1+"?code=opaque#token",
   "https://platform.example.test.evil.test/oauth/return?code=opaque",
   "https://evil.test@platform.example.test/oauth/return?code=opaque",
   "http://platform.example.test/oauth/return?code=opaque",
   "javascript:alert(1)",
   callback1+"/?code=opaque",callback1+"?code=",
   callback1+"?code=opaque&iss=https://evil.test",callback1
 ]) assert.throws(()=>checkedRedirect(url,[callback1],"either",config.supabaseUrl),url);
 assert.throws(()=>checkedRedirect(approved,[callback1],"denied",config.supabaseUrl));
 assert.throws(()=>checkedRedirect(denied,[callback1],"approved",config.supabaseUrl));
 for(const url of ["https://x.test/",callback1+"#fragment",callback1+"?query=1",callback1+" "])assert.throws(()=>callback(url));
});
test("prior authorization requires a known callback and a success result",()=>{
 const redirect=callback2+"?code=opaque&state=opaque";
 assert.deepEqual(existingConsent({redirect_url:redirect},config),{provider:"claude",redirect});
 assert.throws(()=>existingConsent({redirect_url:callback2+"?error=denied"},config));
 assert.throws(()=>existingConsent({redirect_url:"https://evil.test/return?code=x"},config));
});
const readerId="a".repeat(24);
const readerToken="mc1."+readerId+"."+"z".repeat(43);
const receipt={reader_token:readerToken,token_id:readerId,tenant_id:"b".repeat(32)};
test("reader data is accepted only with valid token and tenant format",()=>{
 assert.deepEqual(validateReaderResponse(receipt),{token:readerToken,tokenId:readerId});
 for(const v of [null,{...receipt,reader_token:"invalid"},{...receipt,tenant_id:"bad"},{...receipt,token_id:"c".repeat(24)}])assert.throws(()=>validateReaderResponse(v));
});
test("reader calls only known HTTPS route; no cookies or redirected credential",async()=>{
 const seen=[];
 const fetcher=async(url,init)=>{seen.push({url,init});return Response.json(init.method==="POST"?receipt:{revoked:true});};
 const token="fake-access-"+"a".repeat(30);
 assert.equal((await readerRequest(fetcher,config,token,"issue")).token,readerToken);
 assert.equal(await readerRequest(fetcher,config,token,"revoke",readerId),true);
 for(const r of seen){
  assert.equal(r.url,config.gatewayOrigin+"/v1/reader");
  assert.equal(r.init.headers.Authorization,"Bearer "+token);
  assert.equal(r.init.credentials,"omit");assert.equal(r.init.redirect,"error");
  assert.equal(r.init.cache,"no-store");
 }
 assert.equal(seen[0].init.body,undefined);
 assert.equal(seen[1].init.body,JSON.stringify({token_id:readerId}));
 await assert.rejects(readerRequest(fetcher,config,token,"revoke","invalid"));
 await assert.rejects(readerRequest(async()=>Response.json({error:"403"},{status:403}),config,token,"issue"));
 await assert.rejects(readerRequest(async()=>new Response("not json"),config,token,"issue"));
});
