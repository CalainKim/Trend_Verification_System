// Use the dictionary's durable registry, including its revision, lock and history rules.
import {createReviewRegistry} from './review_registry.mjs';
import {randomUUID} from 'node:crypto';
let body='';
for await(const chunk of process.stdin)body+=chunk;
try{
  const input=JSON.parse(body), registry=createReviewRegistry(process.argv[2]);
  const state=await registry.read();
  if(state.revision!==input.revision)throw Object.assign(Error('다른 화면에서 등록 사전이 변경됐습니다. 다시 불러오세요.'),{status:409});
  const normalized=s=>String(s).normalize('NFKC').toLowerCase().replace(/\s/g,'');
  const candidate=state.groups.find(g=>!g.conceptId&&(g.sourceIds||[]).includes(input.sourceId));
  const existing=state.groups.find(g=>input.conceptId&&g.conceptId===input.conceptId);
  if(candidate&&existing&&candidate.id!==existing.id)throw Error('이 표현은 별도 검토 기록에 있습니다. 사전에서 기록을 함께 검토하세요.');
  const current=existing||candidate||state.groups.find(g=>g.forms.some(f=>normalized(f)===normalized(input.name)));
  if(current&&current.conceptId&&current.conceptId!==input.conceptId)throw Error('이미 다른 개념에 연결된 표현입니다. 기존 연결을 확인하세요.');
  const next={...current,id:current?.id||randomUUID(),name:current?.name||input.name,kind:'속성값',
    conceptId:input.conceptId,axis:input.axis,definition:input.definition,reviewed:true,
    forms:[...new Set([...(current?.forms||[]),input.name])],
    groups:input.groups||current?.groups||[],requiresItems:input.requiresItems||current?.requiresItems||[],
    sourceIds:[...new Set([...(current?.sourceIds||[]),...(input.sourceId?[input.sourceId]:[])])]};
  const groups=current?state.groups.map(g=>g.id===current.id?next:g):[...state.groups,next];
  const saved=await registry.save({revision:input.revision,groups});
  process.stdout.write(JSON.stringify({revision:saved.revision,id:next.conceptId||'local-leaf/'+next.id}));
}catch(error){process.stdout.write(JSON.stringify({error:error.message,status:error.status||400}));process.exitCode=1;}
