const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/../src/dashboard.html','utf8'),script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
assert(html.includes("if(MSI_INSTALL)$('linkButton')"),'Botão somente na instalação MSI');
const make=()=>({children:[],dataset:{},textContent:'',append(...n){this.children.push(...n)},replaceChildren(...n){this.children=n},setAttribute(){},addEventListener(){},showModal(){this.open=true},close(){this.open=false},querySelectorAll(){return []}});
const elements={},$=id=>elements[id]??=make(),calls=[];
let accept=false,state='desconectado',fail='';
const request=async(_,{name,arguments:args})=>{
 calls.push({name,args});
 if(fail&&name!=='integracoes_status')throw Error(fail);
 if(name==='integracao_conectar')state='conectado';
 return {structuredContent:{items:[{target:'codex',state,detail:'<b>x</b>',path:'p',message:''},{target:'claude_desktop',state:'outro',detail:'',message:''}]}};
};
const ctx=vm.createContext({$,localToken:'t',request,confirm:()=>accept,document:{createElement:make}});
vm.runInContext(script.slice(script.indexOf('const linkTexts='),script.indexOf('let cloudBusy=false')),ctx);
const tick=()=>new Promise(r=>setImmediate(r)),button=()=>$('linkItems').children[0].children.find(n=>n.onclick);
(async()=>{
 $('linkButton').onclick();await tick();await tick();
 assert.equal(button().textContent,'Conectar');
 assert(!$('linkItems').children[1].children.some(n=>n.onclick),'Registro de outro programa não oferece ação');
 button().onclick();await tick();
 assert.equal(calls.length,1,'Sem confirmação nada é enviado');
 accept=true;fail='Feche o Claude';button().onclick();await tick();await tick();
 assert.equal($('linkFeedback').textContent,'Feche o Claude');assert.equal($('linkFeedback').dataset.result,'error');
 fail='';button().onclick();await tick();await tick();
 assert.deepEqual(JSON.parse(JSON.stringify(calls.at(-1))),{name:'integracao_conectar',args:{target:'codex',path:'p',confirmed:true}});
 assert.equal(button().textContent,'Desconectar');
 console.log('Conexões: confirmação, erro e estados OK');
})().catch(e=>{console.error(e);process.exit(1)});
