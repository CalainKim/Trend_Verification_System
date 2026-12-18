const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
require(path.join(root,'design/runtime/monitor-integration-model.js'));
const model=globalThis.MonitorIntegrationModel;
const catalog=[
  {id:'C1',title:'판단 시점은?',stage:'맥락',position:1,requirement:'always',dependsOn:[]},
  {id:'Q01',title:'어떤 옷인가?',stage:'품목',position:2,requirement:'always',dependsOn:['C1']},
  {id:'C2',title:'계절의 영향인가?',stage:'맥락',position:3,requirement:'conditional',dependsOn:['C1']},
  {id:'Q11',title:'어떤 판단을 남길까?',stage:'속성',position:4,requirement:'always',dependsOn:['Q01']}
];
const trace=[
  {...catalog[0],status:'completed',summary:'12월 8일까지 확보한 자료입니다.',evidence:[{id:'E1',quote:'원문'}],parentIds:[]},
  {...catalog[1],status:'checking',summary:'시어쉘 패딩의 반응입니다.',selectionReason:'자료 시점이 확인되어 대상 옷을 좁힙니다.',parentIds:['C1']},
  {...catalog[2],status:'skipped',skipReason:'계절 비교 자료가 없습니다.',parentIds:['C1']}
];
assert.deepEqual(model.questionRows(catalog,trace).map(q=>q.id),['C1','Q01']);
assert.deepEqual(model.questionRows(catalog,trace,true).map(q=>q.status),['completed','checking','skipped','pending']);
assert.deepEqual(model.questionLevels(model.questionRows(catalog,trace)).map(level=>level.map(q=>q.id)),[['C1'],['Q01']]);
assert.equal(model.questionRows(catalog,trace)[1].parentIds[0],'C1');
const branches=[{id:'root'},...Array.from({length:16},(_,i)=>({id:'branch'+i,parentIds:['root'],position:i})),{id:'merge',parentIds:['branch0','branch15']}];
assert.deepEqual(model.questionLevels(branches).map(level=>level.length),[1,16,1],'independent siblings share a row without a fixed question limit; joined answers follow both parents');
assert.deepEqual(model.questionLevels([{id:'a'},{id:'b',parentIds:['a']},{id:'c',parentIds:['a','b']}]).map(level=>level.length),[1,1,1],'dependent questions are never flattened into a false parallel row');
assert.notEqual(model.scopeKey({center:'A',start:'1',end:'2'}),model.scopeKey({center:'B',start:'1',end:'2'}));
assert.notEqual(model.scopeKey({center:'A',start:'1',end:'2'}),model.scopeKey({center:'A',start:'1',end:'3'}));

let cursor=0;
const state=[];
const context={
  window:{MonitorIntegrationModel:model},
  React:{createElement:(type,props,...children)=>({type,props:{...props,children}})},
  useState:initial=>{const key=cursor++;if(!(key in state))state[key]=initial;return[state[key],value=>{state[key]=typeof value==='function'?value(state[key]):value}];},
  useRef:value=>({current:value}),useEffect:()=>{},Proof:()=>null,analysisText:v=>v,activeRun:r=>r?.status==='running',STATUS:{running:'분석 중',completed:'완료'},
};
vm.createContext(context);
const babel=require(path.join(root,'design/runtime/vendor/babel.min.js'));
vm.runInContext(babel.transform(fs.readFileSync(path.join(root,'design/runtime/MonitorQuestionBoard.jsx'),'utf8'),{presets:['react']}).code,context);
function render(run){cursor=0;return context.QuestionBoard({run,catalog});}
function nodes(tree){if(Array.isArray(tree))return tree.flatMap(nodes);if(!tree||typeof tree!=='object')return[];return[tree,...nodes(tree.props?.children)];}
function text(tree){if(Array.isArray(tree))return tree.map(text).join('');if(tree==null||typeof tree==='boolean')return'';return typeof tree==='object'?text(tree.props?.children):String(tree);}
let tree=render({id:'test',trace,questionnaire:catalog,status:'running'});
let cards=nodes(tree).filter(n=>n.props?.className==='qb-node');
assert.equal(cards.length,2,'unexecuted and skipped questions must not appear as an execution path');
assert.equal(cards[1].props['data-status'],'checking');
assert.ok(text(tree).includes('근거 대조 중'));
assert.ok(!text(tree).includes('/ 12'));
const fold=nodes(tree).find(n=>n.type==='details'&&n.props.className==='question-board');
fold.props.onToggle({currentTarget:{open:false}});
tree=render({id:'test',trace:[...trace,{id:'extra',title:'추가 질문',status:'draft',parentIds:['Q01']}],status:'running'});
assert.equal(tree.props.open,false,'arriving answers must not reopen a collapsed map');
assert.equal(nodes(tree).filter(n=>n.props?.className==='qb-node').length,3);
cards=nodes(tree).filter(n=>n.props?.className==='qb-node');
cards.find(n=>text(n).includes('판단 시점은?')).props.onClick();
tree=render({id:'test',trace,status:'completed'});
assert.ok(text(tree).includes('12월 8일까지 확보한 자료입니다.'));
const evidence=nodes(tree).find(n=>n.type==='details'&&n.props.className==='qb-evidence');
assert.ok(evidence);
assert.equal(evidence.props.open,undefined,'evidence is initially collapsed');
console.log('Adaptive map: recorded nodes only, preserved collapse, selected evidence, scope isolation passed.');
