const { useEffect, useRef, useState } = React;
const h = React.createElement;
const css = document.createElement('style');
css.textContent = [
  'body:has(.monitor-issues) [data-period-toolbar]{display:none}',
  '.monitor-issues{display:grid;gap:16px;color:var(--color-ink,#21201f);font-family:var(--font-sans,Pretendard,sans-serif);container-type:inline-size;min-width:0}',
  '.monitor-issues *{box-sizing:border-box}.monitor-issues h1,.monitor-issues h2,.monitor-issues p{margin:0}.monitor-issues h1{font-size:26px;font-weight:500;letter-spacing:-.7px}.monitor-issues h2{font-size:18px;font-weight:650;letter-spacing:-.45px}',
  '.mi-top,.mi-head,.mi-controls,.mi-foot,.mi-chips{display:flex;align-items:center;gap:9px;flex-wrap:wrap}.mi-head,.mi-top{justify-content:space-between}.mi-controls{align-items:end;margin-top:6px}',
  '.mi-controls label,.mi-sub,.mi-note,.mi-source{font-size:12px;color:var(--color-muted,#676764);line-height:1.55}.mi-controls label{display:grid;gap:3px;min-width:0}.mi-controls input,.mi-controls select,.mi-controls button,.mi-select,.mi-verify{border:1px solid var(--color-hairline,#dad9d5);border-radius:7px;background:#fff;color:inherit;font:inherit;font-size:13px;padding:6px 8px;max-width:100%}.mi-controls button,.mi-verify,.mi-chip,summary{cursor:pointer}.mi-controls input{font-family:var(--font-mono,monospace);min-width:0}',
  '.mi-card{background:#fff;border:1px solid var(--color-hairline,#d9d8d5);border-radius:12px;padding:20px;display:grid;gap:14px;min-width:0}.mi-chips{gap:6px}.mi-chip,.mi-badge{font:inherit;font-size:12px;color:inherit;background:#fafaf9;border:1px solid #dededb;border-radius:99px;padding:4px 10px}.mi-chip[aria-pressed=true],.mi-verify{background:var(--color-ink,#262522);color:#fff;border-color:transparent}.mi-verify{padding:8px 14px}.mi-num,.mi-rate,.mi-id{font-family:var(--font-mono,monospace);font-variant-numeric:tabular-nums}',
  '.mi-tree{display:grid;grid-template-columns:minmax(74px,.55fr) minmax(0,2.2fr);align-items:center;max-width:760px;padding:6px 0}.mi-center{border-radius:9px;background:#292926;color:#fff;padding:11px;text-align:center;overflow-wrap:anywhere;position:relative;font-weight:650}.mi-center small{display:block;color:#ccc;font-size:10px;font-weight:400;margin-bottom:2px}.mi-center:after{content:"";position:absolute;width:13px;border-top:1px solid #bdbdb7;top:50%;left:100%}.mi-branches{padding-left:13px}.mi-branch{position:relative;display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;padding:8px 0 8px 13px;gap:5px}.mi-branch:before{content:"";position:absolute;left:0;top:0;bottom:0;border-left:1px solid #bdbdb7}.mi-branch:first-child:before{top:50%}.mi-branch:last-child:before{bottom:50%}.mi-branch:after{content:"";position:absolute;top:50%;left:0;width:11px;border-top:1px solid #bdbdb7}.mi-target{padding-left:4px;min-width:0;overflow-wrap:anywhere}.mi-target b,.mi-rate b{font-size:15px}.mi-target small,.mi-rate small{display:block;color:#65655f;font-size:11px;line-height:1.5}.mi-rate{text-align:right}.mi-rate b{font-size:13px}.mi-rate[data-na=true] b{font-family:var(--font-sans);font-weight:500;color:#64645e}',
  '.mi-reactions{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}.mi-reactions div{padding:8px 0;border-top:2px solid #c7c7c2;min-width:0}.mi-reactions span,.mi-reactions small{display:block;font-size:12px}.mi-reactions strong{display:block;font-size:17px;margin-top:5px}.mi-reactions small{color:#61615b}',
  '.mi-note{overflow-wrap:anywhere}.mi-proof{padding:10px 0;border-top:1px solid #ebebe8;font-size:13px;line-height:1.55;overflow-wrap:anywhere}.mi-proof mark{color:inherit;background:#eeeee6;border-radius:3px}.mi-proof small{display:block;font-size:11px;color:#66665f}.mi-run{display:grid;gap:10px}.mi-run summary,.mi-card>details>summary{font-size:13px}.mi-run details{border-top:1px solid #e2e2de;padding-top:8px}.mi-id{font-size:10px}',
  '@container(max-width:490px){.mi-card{padding:13px;gap:12px}.mi-reactions{grid-template-columns:repeat(3,minmax(0,1fr))}.mi-tree{grid-template-columns:minmax(54px,.58fr) minmax(0,1.9fr)}.mi-target b{font-size:13px}.mi-center{font-size:13px;padding:8px 4px}.mi-target small,.mi-rate small{font-size:10px}.mi-controls{gap:6px}.mi-controls label:first-child{width:100%}.mi-controls input{font-size:11px;padding:5px}.mi-rate b{font-size:11px}}',
  '@media(max-width:700px){[data-pane]:has(.monitor-issues){padding:14px 9px 36px!important}.monitor-issues{gap:12px}}'
].join('\n');
if (!document.getElementById('monitor-issue-style')) {css.id='monitor-issue-style';document.head.appendChild(css);}
const initial = {dataset:'all', start:'2026-12-02', end:'2026-12-08',center:''};
function initialScope(){
  const q=new URLSearchParams(window.location.search);
  return {...initial,center:q.get('center')||'',start:q.get('start')||initial.start,end:q.get('end')||initial.end};
}
const number = n=>n.toLocaleString('ko-KR');
const rate = x=>x.percent==null?x.status:(x.percent>0?'+':'')+number(x.percent)+'%';
function Proof({q,tag}) {
  return h('div',{className:'mi-proof'},q.before,h('mark',null,q.hit),q.after,
    h('small',null,[q.reaction,q.source,q.date,q.document].filter(Boolean).join(' / ')));
}
function MonitorIssues({onList}) {
  const [params,setParams]=useState(initialScope),[draft,setDraft]=useState(initialScope);
  const [data,setData]=useState(null),[error,setError]=useState(''),[run,setRun]=useState(null);
  const [busy,setBusy]=useState(false),[verifyError,setVerifyError]=useState('');
  const list=useRef(onList), generation=useRef(0);
  list.current=onList;
  useEffect(()=>{
    const pick=e=>setParams(p=>({...p,center:e.detail}));window.addEventListener('monitor-select',pick);
    return ()=>window.removeEventListener('monitor-select',pick);
  },[]);
  useEffect(()=>{
    const controller=new AbortController(), token=++generation.current;
    setData(null);setError('');setRun(null);setBusy(false);setVerifyError('');
    fetch('/api/monitor/issues?'+new URLSearchParams(params),{signal:controller.signal})
      .then(async r=>{const result=await r.json();if(!r.ok)throw Error(result.error||'자료 조회 실패');return result;})
      .then(result=>{if(generation.current!==token)return;setData(result);
        if(list.current)list.current(result.candidates.slice(0,15).map(({id,kind,label,now})=>({id,kind,label,now})));})
      .catch(e=>{if(!controller.signal.aborted)setError(e.message);});
    return ()=>{controller.abort();generation.current++;};
  },[params]);
  const select=id=>setParams({...params,center:id});
  const dateInput=(name,label)=>h('label',null,label,h('input',{type:'date',value:draft[name],required:true,
    'aria-label':label,onChange:e=>setDraft({...draft,[name]:e.target.value})}));
  async function verify(){
    const token=generation.current;
    setBusy(true);setVerifyError('');
    try{
      const r=await fetch('/api/monitor/verify',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({...params,center:data.center.id})});
      const result=await r.json();if(!r.ok)throw Error(result.error||'검색 실패');
      if(token===generation.current)setRun(result);
    }catch(e){if(token===generation.current)setVerifyError(e.message);}
    finally{if(token===generation.current)setBusy(false);}
  }
  const c=data?.center,tag='';
  return h('section',{className:'monitor-issues','aria-label':'기간별 초기 신호'},
    h('div',{className:'mi-top'},h('h1',null,'초기 신호')),
    h('form',{className:'mi-controls',onSubmit:e=>{e.preventDefault();setParams({...params,start:draft.start,end:draft.end,center:''});}},
      dateInput('start','시작일'),dateInput('end','종료일'),h('button',{type:'submit'},'기간 적용')),
    error?h('p',{role:'alert'},error):!data?h('p',{role:'status'},'저장 문서를 조회하고 있습니다.'):
    h(React.Fragment,null,
      h('div',{className:'mi-card'},h('div',{className:'mi-head'},h('h2',null,'기간별 이슈'),h('span',{className:'mi-sub'},'수집 문서 ',h('b',{className:'mi-num'},number(data.total)),'건')),
        c?h(React.Fragment,null,
          h('div',{className:'mi-chips'},data.candidates.slice(0,5).map(x=>h('button',{key:x.id,className:'mi-chip','aria-pressed':c.id===x.id,onClick:()=>select(x.id)},x.label,' ',number(x.now)))),
          data.candidates.some(x=>x.kind==='person')&&h('div',{className:'mi-chips'},h('span',{className:'mi-sub'},'인물'),data.candidates.filter(x=>x.kind==='person').map(x=>h('button',{key:x.id,className:'mi-chip','aria-pressed':c.id===x.id,onClick:()=>select(x.id)},x.label))),
          h('label',{className:'mi-sub'},'중심 대상 ',h('select',{className:'mi-select',value:c.id,onChange:e=>select(e.target.value)},
            data.candidates.map(x=>h('option',{key:x.id,value:x.id},x.label+' · '+number(x.now)+'건'))))):
          h('p',{className:'mi-note'},'이 기간의 저장 문서에서 확인한 대상이 없습니다.'),
        h('details',null,h('summary',null,'수집 범위'),h('p',{className:'mi-note'},Object.entries(data.sources).map(([s,n])=>s+' '+number(n)+'건').join(' · ')||'해당 기간 자료 없음'),
          h('p',{className:'mi-note'},'저장된 기사, 반응, 작성 문장을 같은 기준으로 집계합니다. 12월 8일은 현재 확보한 구간까지 포함합니다.'))),
      c&&h(React.Fragment,null,
        h('article',{className:'mi-card'},h('div',{className:'mi-head'},h('h2',null,'연결된 태그'),h('span',{className:'mi-sub'},'고유 문서 기준')),
          h('p',{className:'mi-note'},'직전 ',data.previousStart,' ~ ',data.previousEnd,' · 이번 ',data.start,' ~ ',data.end),
          data.relations.length?h('div',{className:'mi-tree'},h('div',{className:'mi-center'},h('small',null,'중심 대상'),c.label),
            h('div',{className:'mi-branches'},data.relations.map(x=>h('div',{className:'mi-branch',key:x.other+'/'+x.item},
              h('div',{className:'mi-target'},h('button',{className:'mi-chip',onClick:()=>select(x.other)},x.label),h('small',null,x.kind==='item'?'연결된 품목':x.itemLabel+' 문맥')),
              h('div',{className:'mi-rate','data-na':x.percent==null},h('b',null,rate(x)),h('small',null,!data.previousTotal&&!data.comparable?'직전 미확보':number(x.previous),' → ',number(x.now),'건')))))):
            h('p',{className:'mi-note'},c.label,' 언급은 ',number(c.now),'건입니다. 같은 옷으로 확인한 직접 관계는 없습니다.'),
          h('p',{className:'mi-note'},data.comparable?'같은 범위에서 늘어난 글 수가 큰 관계부터 표시합니다.':'두 기간의 수집 범위가 달라 건수만 표시합니다.'),
          data.relations.length>0&&h('details',null,h('summary',null,'관계별 근거 문장'),data.relations.map(x=>h('div',{key:x.other+x.item},h('small',null,c.label,' · ',x.itemLabel,' · ',x.label),h(Proof,{q:x.evidence,tag}))))),
        h('article',{className:'mi-card'},h('div',{className:'mi-head'},h('h2',null,c.label+' 반응'),h('span',{className:'mi-sub'},'언급 문서 ',number(c.now),'건')),
          h('div',{className:'mi-reactions'},data.reactions.map(r=>h('div',{key:r.id},h('span',null,r.label),h('strong',{className:'mi-num'},number(r.percent)+'%'),h('small',{className:'mi-num'},number(r.count)+'건')))),
          h('p',{className:'mi-note'},'식별 작성자 ',number(c.authors),'명 · 출처 ',c.sources,'곳 · 한 문서에 같은 대상이 여러 번 등장해도 1건'),
          h('details',null,h('summary',null,'저장 문장 확인'),data.evidence.map(q=>h(Proof,{key:q.source+q.document,q,tag})))),
        h('article',{className:'mi-card'},h('div',{className:'mi-head'},h('h2',null,'질문별 저장 근거'),h('button',{className:'mi-verify',disabled:busy,onClick:verify},busy?'검색 중…':c.label+' 근거 찾기')),
          verifyError&&h('p',{role:'alert'},verifyError),
          run&&h('div',{className:'mi-run'},h('p',{className:'mi-note'},run.label,' · ',run.start,' ~ ',run.end,' · ',number(run.documents),'건 검색'),
            run.questions.map(q=>h('details',{key:q.question},h('summary',null,q.question+' · '+number(q.found)+'건'),
              q.evidence.length?q.evidence.map(e=>h('div',{className:'mi-proof',key:e.id},e.quote,h('small',null,tag,' · ',e.day,' · ',e.source,' · ',e.document_id))):h('p',{className:'mi-note'},'이 질문에 맞는 저장 구절이 없습니다.'))))))));
}
module.exports={MonitorIssues};
