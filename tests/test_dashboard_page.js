// Loads the whole page script, as the app window does, and follows one real refresh.
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/../src/dashboard.html','utf8');
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1].replace('const MSI_INSTALL=false;','const MSI_INSTALL=true;');
const ids=new Set([...html.matchAll(/\bid="([A-Za-z]+)"/g)].map(m=>m[1]));
for(const [,id] of script.matchAll(/\$\('([A-Za-z]+)'\)/g))assert(ids.has(id),'Elemento ausente: '+id);
const make=()=>{const names=new Set();return {value:'',innerHTML:'',textContent:'',dataset:{},style:{},children:[],classList:{add:(...c)=>c.forEach(x=>names.add(x)),remove:(...c)=>c.forEach(x=>names.delete(x)),contains:c=>names.has(c),toggle:(c,v)=>{const on=v===undefined?!names.has(c):!!v;on?names.add(c):names.delete(c);return on}},
 setAttribute(){},removeAttribute(){},getAttribute(){return null},addEventListener(){},append(){},replaceChildren(){},querySelectorAll:()=>[],querySelector:()=>null,focus(){},scrollIntoView(){},closest:()=>null}};
const elements={},calls=[];
const projects=[{id:'p1',name:'Projeto',agents:[{id:'s1:a',name:'Claude',status:'working',activity:'Trabalhando',session:'s1',updated:1}],tasks:[],events:[],links:[],questions:[],requests:[],conversations:[{id:'s1',title:'Site da loja',platform:'claude',updated:1}]}];
const context={console,URLSearchParams,setTimeout:()=>0,clearTimeout(){},setInterval:()=>0,clearInterval(){},navigator:{},history:{replaceState(){}},
 sessionStorage:{getItem:()=>null,setItem(){},removeItem(){}},localStorage:{getItem:()=>null,setItem(){},removeItem(){}},location:{hostname:'127.0.0.1',hash:'#token='+'t'.repeat(48),pathname:'/',search:'',origin:'http://127.0.0.1'},
 document:{getElementById:id=>{assert(ids.has(id),'Elemento ausente: '+id);return elements[id]??=make()},querySelectorAll:()=>[],querySelector:()=>null,createElement:make,addEventListener(){},body:make(),documentElement:make()},
 fetch:async(url,o)=>{const name=JSON.parse(o.body).name;calls.push(name);return {ok:true,json:async()=>({structuredContent:name==='consultar_progresso'?{projects,updated:1,mode:'real'}:{}})}},addEventListener(){},scrollTo(){}};
context.window=context;context.parent=context;context.globalThis=context;
(async()=>{
 vm.runInNewContext(script,context);
 for(let i=0;i<10;i++)await new Promise(r=>setImmediate(r));
 assert(calls.includes('consultar_progresso'),'A página precisa consultar o estado ao abrir');
 assert.match(elements.conversations.innerHTML,/Site da loja/);
 const before=calls.length;await elements.refresh.onclick();assert(calls.length>before,'O botão Atualizar consulta de novo');
 console.log('Page: full load, element references and refresh passed.');
})().catch(e=>{console.error(e);process.exit(1)});
