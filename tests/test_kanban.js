const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const html=fs.readFileSync(__dirname+'/../src/dashboard.html','utf8');
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
new vm.Script(script);
const code=script.slice(script.indexOf("let draggedTask=''"),script.indexOf('const questionDrafts='));
const elements=new Map();
const $=id=>{
 if(!elements.has(id)){
  const o={value:'',textContent:'',disabled:false,open:false,classList:{add(){},remove(){}},showModal(){this.open=true},close(){this.open=false},addEventListener(){}};
  Object.defineProperty(o,'innerHTML',{get(){return this.html||''},set(h){this.html=h;this.value=(h.match(/<option value="([^"]*)" selected>/)||h.match(/<option value="([^"]*)"/)||[])[1]||''}});
  elements.set(id,o);
 }
 return elements.get(id);
};
const compound=(p,id)=>JSON.stringify([p,id]);
const task={id:compound('source','chatgpt-1:t'),rawId:'chatgpt-1:t',project:'source',session:'chatgpt-1',title:'Test',status:'todo',agent:compound('source','chatgpt-1:a')};
const agent={id:task.agent,rawId:'chatgpt-1:a',project:'source',session:'chatgpt-1'};
const data={projects:[{id:'source',name:'Source',conversations:[{id:'chatgpt-1',title:'Imported',platform:'chatgpt'}],agents:[]},{id:'local',name:'Work',conversations:[{id:'thr_1',title:'Work',platform:'codex'}],agents:[{id:'thr_1:w',name:'Worker',session:'thr_1'}]}]};
let request;
const ctx=vm.createContext({$,document:{querySelectorAll:()=>[]},compound,project:()=>({tasks:[task],agents:[agent]}),data,mode:'real',connected:true,localToken:'token',platformNames:{codex:'Work'},esc:s=>String(s),render(){},refresh:async()=>{},request:async(method,args)=>{request=args;return {structuredContent:{ok:true,state:'queued'}}}});
vm.runInContext(code,ctx);
assert.equal(ctx.canExecute(task),true);
assert.equal(ctx.canExecute({...task,dispatch:{state:'requested'}}),false);
ctx.openExecution(task.id);
assert.equal($('executionDialog').open,true);
assert.equal($('confirmExecution').disabled,true);
assert.match($('executionTarget').innerHTML,/Work/);
assert.doesNotMatch($('executionTarget').innerHTML,/Imported/);
$('executionTarget').value='0';$('executionTarget').onchange();
$('executionAgent').value='thr_1:w';
assert.equal($('confirmExecution').disabled,false);
(async()=>{
 await $('confirmExecution').onclick();
 assert.equal(request.name,'solicitar_execucao_tarefa');
 assert.equal(request.arguments.task_id,'t');
 assert.equal(request.arguments.target_session,'thr_1');
 assert.equal(request.arguments.target_agent,'thr_1:w');
 assert.equal(task.status,'todo');
 assert.equal($('executionDialog').open,false);
 console.log('Kanban: imported tasks require connected destination, dispatch confirmation and real status preserved.');
})().catch(e=>{console.error(e);process.exitCode=1});
