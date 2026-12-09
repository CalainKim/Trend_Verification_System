// Durable local ontology overlays. Revision checks prevent a stale tab replacing edits.
import {readFile, mkdir, writeFile, rename, unlink, open} from 'node:fs/promises';
import {dirname} from 'node:path';
import {randomUUID} from 'node:crypto';
import {setTimeout as delay} from 'node:timers/promises';

const fail = (message, status=400) => { throw Object.assign(new Error(message), {status}); };
const text = (value, max=200) => typeof value === 'string' && value.length <= max;
const strings = (value, max=2000) => Array.isArray(value) && value.length <= max && value.every(v=>text(v,500));
const date = value => /^\d{4}-\d{2}-\d{2}$/.test(value || '') && Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0,10) === value;
function validate(groups) {
  if (!Array.isArray(groups) || groups.length > 2000) fail('등록 항목 형식을 확인하세요.');
  const ids=new Set(), forms=new Set(), concepts=new Set();
  for (const g of groups) {
    if (!g || !text(g.id) || !g.id || ids.has(g.id) || !text(g.name,100) || !g.name.trim() ||
        !text(g.kind) || !strings(g.forms) || (g.axis != null && !text(g.axis)) ||
        (g.definition != null && !text(g.definition,2000)) || (g.conceptId != null && !text(g.conceptId)) ||
        (g.excludedDocs != null && !strings(g.excludedDocs,10000)) ||
        ['groups','requiresItems','parts','sourceIds'].some(k=>g[k]!=null&&!strings(g[k]))) fail('등록 항목의 이름과 연결을 확인하세요.');
    ids.add(g.id);
    if (g.conceptId && concepts.has(g.conceptId)) fail('같은 사전 개념은 하나의 항목에 연결하세요.');
    if (g.conceptId) concepts.add(g.conceptId);
    for (const f of g.forms) { if (!f.trim() || forms.has(f)) fail('이미 연결된 표기입니다.'); forms.add(f); }
    if (!Array.isArray(g.observations || []) || (g.observations || []).length > 1000) fail('관측 기록이 너무 많습니다.');
    const observationIds=new Set();
    for (const o of g.observations || []) {
      if (!o || !text(o.id) || !o.id || observationIds.has(o.id) || !date(o.start) || !date(o.end) || o.start>o.end ||
          !strings(o.sources,100) || !strings(o.forms) || !Array.isArray(o.evidence) || o.evidence.length>10000 ||
          !Number.isInteger(o.documents) || o.documents<0 || !Number.isInteger(o.authors) || o.authors<0 ||
          !Number.isInteger(o.corpusDocuments) || o.corpusDocuments<0 || o.documents!==o.evidence.length) fail('관측 기간과 근거를 확인하세요.');
      observationIds.add(o.id);
      for (const e of o.evidence) if (!e || !text(e.docId,500) || !text(e.quote,20000) ||
          !text(e.url,4000) || !text(e.date,50) || !text(e.source,200) || !text(e.form,500)) fail('원문 근거 형식을 확인하세요.');
    }
  }
}
const editable = g => ({id:g.id,name:g.name,kind:g.kind,conceptId:g.conceptId||null,
  ...(g.axis?{axis:g.axis}:{}),definition:g.definition||'',forms:g.forms,excludedDocs:g.excludedDocs||[],
  ...Object.fromEntries(['groups','requiresItems','parts','sourceIds'].filter(k=>g[k]!=null).map(k=>[k,g[k]]))});

export function createReviewRegistry(file) {
  let queue=Promise.resolve();
  async function locked(work) {
    await mkdir(dirname(file),{recursive:true});
    let lock;
    for(let attempt=0;attempt<80;attempt++) {
      try {lock=await open(file+'.lock','wx');break;}
      catch(error) {if(error.code!=='EEXIST')throw error;await delay(25);}
    }
    if(!lock)fail('다른 서버에서 저장 중이거나 저장이 중단됐습니다. 서버 상태를 확인한 뒤 다시 시도하세요.',503);
    try {await lock.writeFile(String(process.pid));return await work();}
    finally {await lock.close();await unlink(file+'.lock');}
  }
  async function read() {
    try {
      const state=JSON.parse(await readFile(file,'utf8'));
      if(state.schemaVersion!==1 || !Number.isInteger(state.revision)) throw Error('Invalid registry');
      validate(state.groups); return state;
    } catch(error) {
      if(error.code==='ENOENT')return {schemaVersion:1,revision:0,groups:[]};
      fail('저장된 사전을 읽을 수 없습니다. 원본 파일을 확인하세요.',503);
    }
  }
  function save(input) {
    const work=queue.then(()=>locked(async()=>{
      const before=await read();
      if(!input || input.revision!==before.revision)fail('다른 화면에서 등록 기록이 변경됐습니다. 다시 불러온 뒤 저장하세요.',409);
      validate(input.groups);
      const old=new Map(before.groups.map(g=>[g.id,g])), incoming=new Set(input.groups.map(g=>g.id));
      if(before.groups.some(g=>!incoming.has(g.id)))fail('개념과 과거 기록은 삭제할 수 없습니다. 표기 연결만 해제하세요.');
      const now=new Date().toISOString();
      const groups=input.groups.map(g=>{
        const previous=old.get(g.id), value=editable({...previous,...g});
        if(previous && previous.conceptId!==value.conceptId && !(previous.conceptId==null && g.reviewed===true && value.conceptId && value.definition.trim()))fail('기존 개념 ID는 유지해야 합니다. 새 후보의 편입은 의미를 검토한 뒤 저장하세요.');
        const prior=new Map((previous?.observations||[]).map(o=>[o.id,o]));
        const observations=[...(previous?.observations||[])];
        for(const o of g.observations||[]) if(!prior.has(o.id))observations.push({
          id:o.id,recordedAt:now,start:o.start,end:o.end,sources:o.sources,forms:o.forms,
          documents:o.documents,authors:o.authors,corpusDocuments:o.corpusDocuments,
          evidence:o.evidence.map(e=>({docId:e.docId,quote:e.quote,url:e.url,date:e.date,source:e.source,form:e.form}))
        });
        const changed=!previous || JSON.stringify(editable(previous))!==JSON.stringify(value);
        const history=[...(previous?.history||[])];
        if(changed)history.push({at:now,before:previous?editable(previous):null,after:value});
        return {...value,createdAt:previous?.createdAt||now,updatedAt:changed||observations.length!==(previous?.observations||[]).length?now:previous.updatedAt,
          ...(previous?.legacyImported||input.legacyImport?{legacyImported:true}:{}),observations,history};
      });
      const state={schemaVersion:1,revision:before.revision+1,groups};
      validate(groups);
      const body=JSON.stringify(state,null,2);
      if(Buffer.byteLength(body)>32*1024*1024)fail('저장 용량을 초과했습니다. 기존 기록은 보존됩니다.',413);
      await mkdir(dirname(file),{recursive:true});
      const temporary=file+'.'+randomUUID()+'.tmp';
      try {await writeFile(temporary,body,{encoding:'utf8',flag:'wx'});await rename(temporary,file);}
      finally {await unlink(temporary).catch(e=>{if(e.code!=='ENOENT')throw e;});}
      return state;
    }));
    queue=work.catch(()=>{});return work;
  }
  return {read,save};
}
