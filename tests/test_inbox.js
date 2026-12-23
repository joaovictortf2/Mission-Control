// Regression test for the dashboard's actual inbox rendering and decision handlers.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(__dirname + '/../src/dashboard.html', 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
new vm.Script(script); // Check syntax of the full dashboard.
const inbox = script.slice(script.indexOf('const questionDrafts='), script.indexOf('const coordinatorDrafts='));
const elements = new Map();
const element = id => {
  if (!elements.has(id)) elements.set(id, {textContent:'', innerHTML:'', attrs:{}, setAttribute(k,v){this.attrs[k]=v;}});
  return elements.get(id);
};
const controls = new Map();
const document = {querySelectorAll(selector){
  const attr = selector.slice(1,-1), name = attr.slice(5).replace(/-([a-z])/g,(_,c)=>c.toUpperCase());
  const matches = [...element('inbox').innerHTML.matchAll(new RegExp('<(?:button|textarea)\\b[^>]*'+attr+'="(\\d+)"[^>]*>', 'g'))];
  const items = matches.map(m=>({dataset:{[name]:m[1],decision:m[0].match(/data-decision="([^"]+)"/)?.[1]}}));
  controls.set(selector,items); return items;
}};
const questions = [
  {project:'demo',session:'a',question_id:'pending',agent_name:'Agente A',question:'Pergunta pendente',created:100,decision:null},
  {project:'demo',session:'a',question_id:'old',agent_name:'Agente B',question:'Pergunta antiga',created:90,decision:'reply',response:'Resposta preservada',answered:110,received:120},
  {project:'demo',session:'b',question_id:'new',agent_name:'Agente C',question:'Outra pergunta',created:80,decision:'reject',response:'Justificativa',answered:130},
];
const esc = s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let scoped = questions, lastRequest;
const context = vm.createContext({document, $:element, esc, empty:s=>s, mode:'real', connected:true, render(){context.renderInbox(scoped)}, async request(method,msg){lastRequest=msg;const q=questions.find(q=>q.question_id===msg.arguments.question_id);Object.assign(q,{decision:msg.arguments.decision,response:msg.arguments.response,answered:140});return {structuredContent:{ok:true}}},async refresh(){context.renderInbox(scoped)}});
vm.runInContext(inbox,context);
(async()=>{
  context.renderInbox(scoped);
  assert.match(element('inbox').innerHTML,/Pergunta pendente/);
  assert.doesNotMatch(element('inbox').innerHTML,/Pergunta antiga|Outra pergunta/);
  assert.equal(element('pendingQuestionsBadge').textContent,1);
  assert.equal(element('historyQuestionsBadge').textContent,2);
  element('historyQuestionsTab').onclick();
  assert.equal(element('historyQuestionsTab').attrs['aria-pressed'],'true');
  assert.match(element('inbox').innerHTML,/Resposta preservada/);
  assert.match(element('inbox').innerHTML,/Resposta em/);
  assert.doesNotMatch(element('inbox').innerHTML,/data-q-choice|Pergunta pendente/);
  assert.ok(element('inbox').innerHTML.indexOf('Outra pergunta')<element('inbox').innerHTML.indexOf('Pergunta antiga'));
  scoped=questions.filter(q=>q.session==='a');context.renderInbox(scoped);
  assert.doesNotMatch(element('inbox').innerHTML,/Outra pergunta/);
  element('pendingQuestionsTab').onclick();
  controls.get('[data-q-choice]')[0].onclick();
  await controls.get('[data-q-confirm]')[0].onclick();
  assert.equal(lastRequest.arguments.question_id,'pending');
  assert.equal(lastRequest.arguments.decision,'approve');
  assert.match(element('inbox').innerHTML,/Nenhuma pergunta pendente/);
  assert.equal(element('pendingQuestionsBadge').textContent,0);
  element('historyQuestionsTab').onclick();
  assert.match(element('inbox').innerHTML,/Pergunta pendente/);
  assert.match(element('inbox').innerHTML,/Aprovada/);
  assert.match(element('inbox').innerHTML,/Resposta preservada/);
  const keyboardQuestion={...questions[0],question_id:'keyboard',decision:null,response:null};
  questions.push(keyboardQuestion);scoped=questions.filter(q=>q.session==='a');
  element('pendingQuestionsTab').onclick();
  let draft=controls.get('[data-draft]')[0],prevented=0;
  draft.value='Resposta pelo teclado';
  const keyEvent={key:'Enter',preventDefault(){prevented++}};
  await draft.onkeydown({...keyEvent,shiftKey:true});
  await draft.onkeydown({...keyEvent,isComposing:true});
  assert.equal(prevented,0);
  assert.equal(keyboardQuestion.decision,null);
  await draft.onkeydown({...keyEvent,repeat:true});
  assert.equal(keyboardQuestion.decision,null);
  await draft.onkeydown(keyEvent);
  assert.equal(keyboardQuestion.decision,'reply');
  assert.equal(keyboardQuestion.response,'Resposta pelo teclado');
  assert.equal(prevented,2);
  console.log('Inbox regression: pending/history, scope, ordering, approval and retained answer passed.');
})().catch(e=>{console.error(e);process.exitCode=1});
