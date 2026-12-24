const assert=require('node:assert/strict');
const fs=require('node:fs');const vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/../src/dashboard.html','utf8');
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];new vm.Script(script);
const elements=new Map();const $=id=>{if(!elements.has(id)){const classes=new Set();elements.set(id,{checked:false,disabled:false,textContent:'',open:false,classList:{toggle:(name,v)=>v?classes.add(name):classes.delete(name),add:name=>classes.add(name),contains:name=>classes.has(name)},addEventListener(){},showModal(){this.open=true;},close(){this.open=false;}})}return elements.get(id)};
let offline=false;const calls=[];let automatic=false;
const request=async(method,{name,arguments:args})=>{calls.push(name);if(name==='consultar_atualizacao')return {structuredContent:{current:'1.10.0',automatic,installed:true}};if(name==='verificar_atualizacao'){if(offline)throw Error('offline');return {structuredContent:{current:'1.10.0',latest:'1.10.1',available:true,automatic,installed:true}};}if(name==='configurar_atualizacao'){automatic=args.automatic;return {structuredContent:{current:'1.10.0',automatic,installed:true}};}throw Error('Unexpected installation');};
const opened=[];const context=vm.createContext({$,localToken:'token',request,window:{open:u=>opened.push(u)}});vm.runInContext(script.slice(script.indexOf('let updateInfo='),script.indexOf('render();start();')),context);
(async()=>{await context.checkUpdates(true);assert.match($('updateAvailability').textContent,/1\.10\.1/);assert.equal($('automaticUpdate').checked,false);assert.equal($('updateInstall').classList.contains('hidden'),false);assert(!calls.includes('instalar_atualizacao'));$('automaticUpdate').checked=true;await $('automaticUpdate').onchange();assert.equal(automatic,true);offline=true;await context.checkUpdates();assert.match($('updateAvailability').textContent,/conexão/);assert.equal($('updateInstall').classList.contains('hidden'),true);assert(!calls.includes('instalar_atualizacao'));console.log('Updater UI: notification, opt-in preference, offline fallback, no unsolicited install passed.');})().catch(e=>{console.error(e);process.exitCode=1});
// Instalação MSI: só avisa e abre a página oficial.
(async()=>{await new Promise(r=>setTimeout(r,50));const info={current:'2.0.0',latest:'2.0.1',available:true,installed:false,managed:'msi',automatic:false,url:'https://github.com/joaovictortf2/Mission-Control/releases/tag/v2.0.1'};
const hidden=id=>$(id).classList.contains('hidden');
context.renderUpdateInfo(info);assert(!hidden('updateDownload'));assert(hidden('updateInstall'));assert(hidden('automaticUpdateRow'));assert.match($('updateAvailability').textContent,/2\.0\.1/);
$('updateDownload').onclick();assert.deepEqual(opened,[info.url]);
context.renderUpdateInfo({...info,url:'https://example.com/x'});$('updateDownload').onclick();assert.equal(opened.length,1);
context.renderUpdateInfo({...info,latest:'2.0.0',available:false,url:''});assert(hidden('updateDownload'));assert.match($('updateAvailability').textContent,/atualizado/);
})().catch(e=>{console.error(e);process.exit(1)});
