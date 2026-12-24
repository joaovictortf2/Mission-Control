import {checkedRedirect,consentDetails,desktopRedirect,entry,existingConsent,inviteCode,portalRequest,readerRequest,restorePending,TOKEN_ID,validateConfig} from "./security.mjs";
const $=id=>document.getElementById(id);
const panels=["loading","login","join","pair","consent","existing","reader"];
const PENDING="mc-pending", VERIFIER="mc-auth-code-verifier";
const providerName=p=>p==="chatgpt"?"ChatGPT":"Claude";
let auth, config, requestId, user=null, request=null, existing=null, email="", busy=false, attempts=0, cooldownUntil=0;
let signInFailures=0, signInBlockedUntil=0;
let receipt=null, desktop=null, invite=null, confirmLeave=false;
function panel(id){for(const p of panels) $(p).hidden=p!==id;}
function notice(text,error=false){$("message").textContent=text;$("message").dataset.error=String(error);}
function setButtons(){
  for(const b of document.querySelectorAll("button")) b.disabled=busy;
  $("sendCode").disabled=busy||Date.now()<cooldownUntil;
  $("resend").disabled=busy||Date.now()<cooldownUntil;
  $("verifyCode").disabled=busy||attempts>=5;
  $("signIn").disabled=busy||Date.now()<signInBlockedUntil;
}
function assert(ok){if(!ok)throw new Error("Operação inválida.");}
function clearSensitive(){
  receipt=null;
  $("readerToken").value="";
  $("readerToken").type="password";
  $("readerTokenId").textContent="";
  $("reveal").textContent="Mostrar";
  $("newToken").hidden=true;
  $("inviteLink").value="";$("newInvite").hidden=true;
}
function clearAccount(){
  user=null; request=null; existing=null; email=""; attempts=0; cooldownUntil=0;
  clearSensitive();
  $("email").value=""; $("email").disabled=false; $("otp").value="";
  $("loginEmail").value=""; $("password").value="";
  showLogin("passwordForm");
  $("revokeId").value=""; $("invite").value=""; $("admin").hidden=true;
  $("invitesList").replaceChildren(); $("membersList").replaceChildren();
  $("consentEmail").textContent=""; $("readerEmail").textContent="";
  $("grantsList").replaceChildren();
  panel("login");
}
function showLogin(id){for(const f of ["passwordForm","emailForm","otpForm"]) $(f).hidden=f!==id;}
async function run(fn,failure) {
  if(busy)return;
  busy=true;setButtons();notice("");
  try { await fn(); } catch { notice(failure,true); }
  finally {busy=false;setButtons();}
}
async function copyText(text){
  try{await navigator.clipboard.writeText(text);return true;}catch{}
  // Blocked or unavailable clipboard API: classic copy from a temporary field, still inside the click.
  const field=document.createElement("textarea");field.value=text;field.readOnly=true;field.style.position="fixed";field.style.opacity="0";
  document.body.append(field);field.select();
  let done=false;try{done=document.execCommand("copy");}catch{}
  field.remove();return done;
}
async function copyFrom(button,text,field){
  const label=button.dataset.label??=button.textContent;
  if(await copyText(text)){button.textContent="Copiado ✓";setTimeout(()=>{button.textContent=label;},2500);return true;}
  field.focus();field.select();button.textContent="Use Ctrl+C";setTimeout(()=>{button.textContent=label;},6000);
  return false;
}
async function signedIn(){
  const r=await auth.getUser();
  assert(!r.error && r.data?.user?.id && r.data.user.email);
  user=r.data.user;
  $("otp").value="";
  await proceed();
}
const api=async(method,path,body)=>portalRequest(fetch,config,await accessToken(),method,path,body);
// An invite that came in the link is used without being displayed: it looks like a password and is one.
function showInvite(){
  $("invite").value=""; $("inviteBox").hidden=Boolean(invite);
  $("joinHint").textContent=invite?"Seu convite foi reconhecido.":"Falta só o convite.";
}
async function proceed(){
  const profile=await api("GET","/v1/profile");
  if(profile.member!==true){
    $("joinEmail").textContent=user.email; showInvite(); panel("join"); return;
  }
  invite=null;
  if(desktop){$("pairEmail").textContent=user.email;panel("pair");return;}
  if(!requestId){
    $("readerEmail").textContent=user.email;
    $("readerOrigin").textContent=config.gatewayOrigin;
    $("admin").hidden=profile.admin!==true; $("leaveBox").hidden=profile.admin===true;
    panel("reader");
    if(profile.admin===true)await showAdmin();
    return;
  }
  const out=await auth.oauth.getAuthorizationDetails(requestId);
  if(out.error || !out.data){
    panel("loading"); $("loadingText").textContent="O pedido de conexão não está disponível. Volte à plataforma e inicie uma nova conexão."; return;
  }
  if(typeof out.data.authorization_id==="string"){
    request=consentDetails(out.data,requestId,user.id,config);
    $("consentTitle").textContent="Conectar "+providerName(request.provider)+"?";
    $("consentEmail").textContent=user.email;
    $("redirectUri").textContent=request.redirectUris[0];
    $("scopes").replaceChildren();
    const items=request.scopes.length?request.scopes:[{raw:"",label:"Nenhuma permissão de identidade adicional informada."}];
    for(const s of items){const li=document.createElement("li");li.textContent=s.label+(s.raw?" ("+s.raw+")":"");$("scopes").append(li);}
    panel("consent");
  }else{
    existing=existingConsent(out.data,config);
    $("existingTitle").textContent=providerName(existing.provider)+" já está autorizado";
    panel("existing");
  }
}
async function sendCode(address){
  assert(address && address.length<=254 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address));
  assert(Date.now()>=cooldownUntil);
  cooldownUntil=Date.now()+60_000;
  const res=await auth.signInWithOtp({email:address,options:{shouldCreateUser:true}});
  // Use a generic response for privacy; provider still enforces delivery and rate limits.
  email=address; attempts=0; $("otp").value="";
  showLogin("otpForm");
  notice("Se o e-mail estiver apto, você receberá o código. Aguarde até 60 segundos para reenviar.");
  if(res.error) return; // do not display account existence or provider error details
}
async function enter(){
  // Validation of account and consent is independent of the sign-in response.
  try { await signedIn(); }
  catch{
    panel("loading");$("loadingText").textContent="Não foi possível confirmar o cliente ou a conta. Nenhuma autorização será concedida.";
    await auth.signOut({scope:"local"}).catch(()=>{});
  }
}
async function passwordSignIn(address,password){
  assert(Date.now()>=signInBlockedUntil);
  assert(address && address.length<=254 && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(address) && password && password.length<=256);
  const result=await auth.signInWithPassword({email:address,password});
  if(result.error || !result.data?.session){
    // Local delay only complements the provider rate limits. Same text for every cause.
    signInFailures++;
    if(signInFailures>=5){signInFailures=0;signInBlockedUntil=Date.now()+60_000;}
    notice("E-mail ou senha incorretos, ou muitas tentativas. Confira e tente novamente em instantes.",true);
    return;
  }
  signInFailures=0;
  await enter();
}
$("passwordForm").addEventListener("submit",e=>{
  e.preventDefault();
  if(busy)return;
  const password=$("password").value;$("password").value="";
  run(()=>passwordSignIn($("loginEmail").value.trim(),password),"Não foi possível entrar. Aguarde um pouco e tente novamente.");
});
$("useCode").addEventListener("click",()=>{if(busy)return;$("password").value="";notice("");showLogin("emailForm");});
$("usePassword").addEventListener("click",()=>{if(busy)return;notice("");showLogin("passwordForm");});
$("google").addEventListener("click",()=>run(async()=>{
  // The provider round trip leaves this page: keep only what this visit was for, for ten minutes.
  sessionStorage.setItem(PENDING,JSON.stringify({authorizationId:requestId,desktop,invite,until:Date.now()+600_000}));
  const r=await auth.signInWithOAuth({provider:"google",options:{redirectTo:location.origin+location.pathname,skipBrowserRedirect:true,queryParams:{prompt:"select_account"}}});
  assert(!r.error && r.data?.url);
  const target=new URL(r.data.url);
  assert(target.origin===config.supabaseUrl && target.pathname==="/auth/v1/authorize");
  location.assign(target.href);
},"Não foi possível abrir o login do Google. Tente novamente."));
$("joinForm").addEventListener("submit",e=>{
  e.preventDefault();
  run(async()=>{
    let code; try{code=invite||inviteCode($("invite").value);}catch{notice("Esse convite não parece completo. Copie o link inteiro que você recebeu.",true);return;}
    const r=await api("POST","/v1/join",{invite:code});
    if(r.member!==true){invite=null;showInvite();notice(r.reason==="full"?"Esta nuvem atingiu o limite de pessoas. Fale com quem enviou o convite.":"Convite inválido, usado ou vencido. Peça um novo a quem enviou.",true);return;}
    invite=null;$("invite").value="";await proceed();notice("Conta criada.");
  },"Não foi possível criar a conta agora. Aguarde um minuto e tente novamente.");
});
$("pairConfirm").addEventListener("click",()=>run(async()=>{
  assert(desktop && user);
  const r=await api("POST","/v1/pair",{challenge:desktop.challenge});
  const target=desktopRedirect(desktop,r.code); desktop=null;
  await auth.signOut({scope:"local"}).catch(()=>{});
  location.assign(target);
},"Não foi possível conectar. Volte ao Mission Control e clique em Entrar de novo."));
$("pairCancel").addEventListener("click",()=>run(async()=>{desktop=null;await signOut();notice("Conexão cancelada. Você pode fechar esta página.");},"Feche esta página para cancelar."));
$("cancelJoin").addEventListener("click",()=>run(signOut,"Feche esta página para sair."));
const day=v=>new Date(v).toLocaleDateString("pt-BR");
function row(list,text,label,action){
  const li=document.createElement("li"),span=document.createElement("span");span.textContent=text;li.append(span);
  if(label){const b=document.createElement("button");b.className="secondary danger";b.textContent=label;let sure=false;
    b.addEventListener("click",()=>{if(busy)return;if(!sure){sure=true;b.textContent="Confirmar";return;}run(action,"Não foi possível concluir. Tente novamente.");});li.append(b);}
  list.append(li);
}
async function showAdmin(){
  const v=await api("POST","/v1/admin",{action:"list"});
  assert(Array.isArray(v.members) && Array.isArray(v.invites));
  const invites=$("invitesList"),members=$("membersList");invites.replaceChildren();members.replaceChildren();
  if(!v.invites.length)row(invites,"Nenhum convite ativo.");
  for(const i of v.invites)row(invites,`Usado ${i.uses} de ${i.max_uses} · vale até ${day(i.expires_at)}`,"Cancelar convite",async()=>{await api("POST","/v1/admin",{action:"revoke_invite",id:i.id});await showAdmin();notice("Convite cancelado.");});
  for(const m of v.members)row(members,m.email+(m.admin?" · responsável":""),m.admin?null:"Remover",async()=>{await api("POST","/v1/admin",{action:"remove_member",id:m.id});await showAdmin();notice("Acesso removido e dados da nuvem apagados.");});
}
$("createInvite").addEventListener("click",()=>run(async()=>{
  const r=await api("POST","/v1/admin",{action:"invite",days:7,uses:10});
  $("inviteLink").value=location.origin+location.pathname+"#convite="+inviteCode(r.invite);$("newInvite").hidden=false;
  await showAdmin();notice("Link criado. Copie e envie.");
},"Não foi possível criar o convite."));
$("copyInvite").addEventListener("click",()=>run(async()=>{assert($("inviteLink").value);if(await copyFrom($("copyInvite"),$("inviteLink").value,$("inviteLink")))notice("Link copiado.");else notice("O navegador bloqueou a cópia. O link está selecionado: use Ctrl+C.",true);},"Não foi possível copiar. Selecione o link manualmente."));
$("leave").addEventListener("click",()=>{
  if(busy)return;
  if(!confirmLeave){confirmLeave=true;$("leave").textContent="Confirmar exclusão";return;}
  run(async()=>{await api("DELETE","/v1/account");confirmLeave=false;$("leave").textContent="Excluir conta e dados da nuvem";await signOut();notice("Conta e dados da nuvem excluídos.");},"Não foi possível excluir agora.");
});
$("emailForm").addEventListener("submit",e=>{e.preventDefault();run(()=>sendCode($("email").value.trim()),"Não foi possível iniciar o acesso. Tente novamente mais tarde.");});
$("resend").addEventListener("click",()=>run(()=>sendCode(email),"Ainda não é possível reenviar o código."));
$("changeEmail").addEventListener("click",()=>{
  if(busy)return; email=""; attempts=0;$("otp").value="";$("email").value="";
  showLogin("emailForm");notice("");setButtons();
});
$("otpForm").addEventListener("submit",e=>{
  e.preventDefault();
  run(async()=>{
    assert(email && attempts<5 && /^[0-9]{6,10}$/.test($("otp").value));
    const code=$("otp").value; $("otp").value=""; attempts++;
    const result=await auth.verifyOtp({email,token:code,type:"email"});
    if(result.error || !result.data?.session){
      notice(attempts>=5?"Limite local de tentativas atingido. Solicite um novo código.":"Código inválido ou expirado. Verifique sua caixa de entrada.",true);
      return;
    }
    await enter();
  },"Não foi possível verificar o código.");
});
async function decide(approve){
  assert(request && requestId && user);
  const response=approve?
    await auth.oauth.approveAuthorization(requestId,{skipBrowserRedirect:true}):
    await auth.oauth.denyAuthorization(requestId,{skipBrowserRedirect:true});
  assert(!response.error && response.data);
  const redirect=checkedRedirect(response.data.redirect_url,request.redirectUris,approve?"approved":"denied",config.supabaseUrl);
  requestId=null;request=null;clearSensitive();
  location.assign(redirect);
}
$("approve").addEventListener("click",()=>run(()=>decide(true),"A aprovação não pôde ser confirmada. Retorne à plataforma e tente novamente."));
$("deny").addEventListener("click",()=>run(()=>decide(false),"A recusa não pôde ser confirmada. Retorne à plataforma."));
$("continueExisting").addEventListener("click",()=>{
  if(!existing || busy)return;
  const redirect=existing.redirect;existing=null;requestId=null;clearSensitive();location.assign(redirect);
});
async function signOut(){
  assert(auth && user);
  const r=await auth.signOut({scope:"local"});
  if(r.error)throw new Error("Não foi possível sair.");
  requestId=null;desktop=null;invite=null;clearAccount();notice("Sessão encerrada. Os tokens de leitura e autorizações anteriores não foram revogados.");
}
for(const id of ["cancelConsent","cancelExisting","signOut"]) $(id).addEventListener("click",()=>run(signOut,"Não foi possível encerrar a sessão. Feche esta página e retorne à plataforma."));
async function accessToken(){
  assert(user);
  const r=await auth.getSession();
  assert(!r.error && r.data?.session?.user?.id===user.id);
  return r.data.session.access_token;
}
$("generate").addEventListener("click",()=>run(async()=>{
  if(receipt){notice("Copie ou oculte a credencial atual antes de gerar outra.",true);return;}
  const res=await readerRequest(fetch,config,await accessToken(),"issue");
  receipt=res;
  $("readerToken").type="password";$("readerToken").value=res.token;
  $("readerTokenId").textContent=res.tokenId;$("newToken").hidden=false;
  $("revokeId").value=res.tokenId;notice("Nova credencial gerada. Copie-a para o Mission Control.");
},"Não foi possível gerar a credencial. Confira se sua sessão está válida."));
$("reveal").addEventListener("click",()=>{
  if(!receipt || busy)return;
  const show=$("readerToken").type==="password";
  $("readerToken").type=show?"text":"password";$("reveal").textContent=show?"Ocultar":"Mostrar";
});
$("copyToken").addEventListener("click",()=>run(async()=>{
  assert(receipt);const token=receipt.token;
  if(!await copyFrom($("copyToken"),token,$("readerToken"))){$("readerToken").type="text";$("readerToken").select();notice("O navegador bloqueou a cópia. A credencial está selecionada: use Ctrl+C.",true);return;}
  notice("Copiado. Cole o token no Mission Control. Substitua o conteúdo da área de transferência depois.");
},"Não foi possível copiar. Use Mostrar e selecione a credencial manualmente."));
$("clearToken").addEventListener("click",()=>{if(busy)return;clearSensitive();notice("Token ocultado. A credencial continua válida até ser revogada ou expirar.");});
$("revokeForm").addEventListener("submit",e=>{
  e.preventDefault();
  run(async()=>{
    const tokenId=$("revokeId").value.trim();
    assert(TOKEN_ID.test(tokenId));
    const revoked=await readerRequest(fetch,config,await accessToken(),"revoke",tokenId);
    if(revoked && receipt?.tokenId===tokenId)clearSensitive();
    notice(revoked?"Credencial revogada.":"Não foi encontrada uma credencial ativa com esse identificador.");
  },"Não foi possível revogar a credencial.");
});
async function showGrants() {
  const r=await auth.oauth.listGrants();
  assert(!r.error && Array.isArray(r.data));
  const list=$("grantsList");list.replaceChildren();
  const known=r.data.filter(g=>config.clients.some(c=>c.id===g.client?.id));
  if(!known.length){
    const li=document.createElement("li");li.textContent="Nenhuma autorização conhecida encontrada.";list.append(li);
  }
  for(const grant of known){
    const c=config.clients.find(c=>c.id===grant.client.id);
    const li=document.createElement("li");
    const label=document.createElement("span");label.textContent=providerName(c.provider)+" ";
    const button=document.createElement("button");button.textContent="Revogar autorização";button.className="secondary danger";
    button.addEventListener("click",()=>run(async()=>{
      const r=await auth.oauth.revokeGrant({clientId:c.id});assert(!r.error);
      await showGrants();
      notice("Autorização revogada no provedor. Tokens emitidos podem permanecer úteis até expirarem.");
    },"Não foi possível revogar a autorização OAuth."));
    li.append(label,button);list.append(li);
  }
}
$("listGrants").addEventListener("click",()=>run(showGrants,"Não foi possível consultar suas autorizações."));
addEventListener("pagehide",clearSensitive);
addEventListener("pageshow",event=>{if(event.persisted)location.reload();});
setInterval(()=>{
  if(!busy)setButtons();
  const seconds=Math.max(0,Math.ceil((cooldownUntil-Date.now())/1000));
  $("resend").textContent=seconds?"Reenviar código ("+seconds+"s)":"Reenviar código";
  $("sendCode").textContent=seconds?"Aguarde ("+seconds+"s)":"Enviar código";
},1000);
function browserStorage(){
  // The session stays in memory. Only the one-time PKCE verifier survives the provider round trip, in this tab.
  const memory=new Map();
  return {
    getItem:k=>k===VERIFIER?sessionStorage.getItem(k):memory.get(k)??null,
    setItem:(k,v)=>{if(k===VERIFIER)sessionStorage.setItem(k,v);else memory.set(k,v);},
    removeItem:k=>{if(k===VERIFIER)sessionStorage.removeItem(k);else memory.delete(k);}
  };
}
async function initialize(){
  const visit=entry(location.href);
  const pending=visit.code||visit.failed?restorePending(sessionStorage.getItem(PENDING)):null;
  sessionStorage.removeItem(PENDING);
  requestId=pending?pending.authorizationId:visit.authorizationId;
  desktop=pending?pending.desktop:visit.desktop;
  invite=pending?pending.invite:visit.invite;
  // No request identifier or invite in referrers/history after capture.
  history.replaceState(null,"",location.pathname);
  config=validateConfig((await import("./config.mjs")).default);
  assert(location.protocol==="https:" && globalThis.supabase?.createClient);
  auth=globalThis.supabase.createClient(config.supabaseUrl,config.publishableKey,{
    auth:{persistSession:true,storage:browserStorage(),storageKey:"mc-auth",autoRefreshToken:false,detectSessionInUrl:false,flowType:"pkce"}
  }).auth;
  const google=config.loginProviders.includes("google");
  $("googleLogin").hidden=!google; $("emailLogin").open=!google;
  if(visit.code && pending){
    const r=await auth.exchangeCodeForSession(visit.code);
    sessionStorage.removeItem(VERIFIER);
    if(!r.error && r.data?.session){await enter();return;}
  }
  sessionStorage.removeItem(VERIFIER);
  panel("login");
  if(visit.code||visit.failed)notice("O login não foi concluído. Tente novamente.",true);
}
initialize().catch(()=>{
  panel("loading");$("loadingText").textContent="A página não está configurada ou não pode ser carregada com segurança. Informe o responsável pela implantação.";
});
