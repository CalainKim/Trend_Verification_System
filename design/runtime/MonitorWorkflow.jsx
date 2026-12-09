const {useState,useEffect,useRef}=React;
function useViewState(key,fallback){
  const model=window.MonitorIntegrationModel;
  const [saved,setSaved]=useState(()=>({key,value:model.viewValue(key,fallback)}));
  const value=saved.key===key?saved.value:model.viewValue(key,fallback);
  function update(next){setSaved(previous=>{const before=previous.key===key?previous.value:model.viewValue(key,fallback),value=typeof next==='function'?next(before):next;model.writeView(key,value);return {key,value};});}
  return [value,update];
}
function viewKey(data){return [data.dataset,data.center?.id,data.start,data.end].join('/');}
const KINDS={person:'인물',brand:'브랜드',item:'품목',product:'상품',detail:'디테일',textile:'소재',material:'소재',fit:'핏',expression:'표현',pattern:'패턴',attribute:'속성'};
Object.assign(KINDS,{care:'관리',closure:'여밈',collar:'칼라',color:'색상',fill_type:'충전재',finish:'가공',form:'형태',function:'기능',leg_shape:'바지 형태',length:'기장',market_name:'상품명',neck:'넥라인',rise:'밑위',shoulder:'어깨',sleeve:'소매',style:'스타일',tuck:'턱',waistband:'허리'});
const VERDICTS={CONFIRM:'확정',HOLD:'보류',REJECT:'기각'};
const STATUS={prepared:'분석 대기',queued:'분석 대기',running:'분석 중',completed:'분석 완료',complete:'분석 완료',done:'분석 완료',failed:'분석 실패',cancelled:'취소',interrupted:'중단'};
const numeric=n=>Number(n||0).toLocaleString('ko-KR');
const text=v=>typeof v==='string'?v:v==null?'':Array.isArray(v)?v.map(text).join('\n'):typeof v==='object'?v.summary||v.reason||v.label||v.text||'':String(v);
const activeRun=r=>r&&['prepared','running','queued','pending'].includes(r.status);
const completed=r=>r&&['completed','complete','done','succeeded'].includes(r.status);
function startScope(){const q=new URLSearchParams(location.search);return {dataset:'all',start:q.get('start')||'2026-12-02',end:q.get('end')||'2026-12-08',center:q.get('center')||''};}
async function api(url,options={}){const r=await fetch(url,options);const d=await r.json();if(!r.ok)throw Error(d.error||d.message||'자료를 불러오지 못했습니다.');return d;}
function Empty({children}){return <p className="empty">{children}</p>;}
function Proof({q}){
  const target=text(q.targetLabel||q.target),scope={direct:'직접 평가',garment_related:'같은 옷의 관련 평가'}[q.scope]||'';
  return <article className="proof">
    {(target||scope)&&<div className="proof-target">{[target,scope].filter(Boolean).join(' / ')}</div>}
    <div>{q.before||''}<mark>{q.hit||q.quote||q.text||''}</mark>{q.after||''}</div>
    <div className="proof-meta"><span>{q.reaction||q.sentiment||''}</span><span>{q.source||''}</span><time>{q.date||q.day||''}</time></div>
    {!!q.parts?.length&&<details><summary>평가 대상과 이유</summary>{q.parts.map((p,i)=><div key={i}><strong>{p.targetLabel||p.target} / {p.polarity==='negative'?'부정':p.polarity==='positive'?'긍정':p.polarity}</strong><p>{p.before}<mark>{p.hit}</mark>{p.after}</p></div>)}</details>}
    {!!q.passages?.length&&<details><summary>연결을 확인한 구절</summary>{q.passages.map((p,i)=><p key={i}>{p}</p>)}<p className="proof-id">{q.pathLabels?.filter(Boolean).join(' → ')}</p></details>}
    <details><summary>문서 정보</summary><p className="proof-id">{q.document||q.document_id||q.id}</p>{q.body&&<p>{q.body}</p>}</details>
  </article>;
}
function ReactionStats({data,selected,onPick}){return <div className="summary-band">{(data.reactions||[]).map(r=><button type="button" key={r.id} className="summary-stat" data-tone={r.id} aria-pressed={selected===r.id} onClick={()=>onPick?.(r.id)}><span className="stat-label">{r.label}</span><strong>{numeric(r.percent)}<small>%</small></strong><small>{numeric(r.count)}건</small></button>)}</div>;}
function relationTone(edge){
  return edge.reactionTone||'neutral';
}
function relationName(edge,center,repeated){if(edge.kind==='item'&&center?.kind==='brand')return center.label+' '+edge.label;if(edge.kind==='brand'&&edge.itemLabel&&!edge.label.includes(edge.itemLabel))return edge.label+' '+edge.itemLabel;if(edge.kind==='person'&&edge.itemLabel)return edge.label+' 착용 '+edge.itemLabel;const label=edge.label==='시어쉘 겉감'?'시어쉘':edge.label;return repeated&&edge.itemLabel?label+' '+edge.itemLabel:label;}
function RelationList({title,edges,center,onSelect,expanded=false}){
  if(!edges.length)return null;
  return <details className="relation-list" open={expanded||undefined}><summary>{title} ({numeric(edges.length)}개 관계)</summary>
    {edges.map(e=><div className="relation-row" key={e.edgeId}><button onClick={()=>onSelect(e.other)}>
      {relationName(e,center,edges.filter(x=>x.label===e.label).length>1)} <small>({{positive:'긍정',negative:'부정',neutral:'중립'}[relationTone(e)]||'중립'})</small>
    </button></div>)}
  </details>;
}
function RelationGraph({data,onSelect}){
  const key=viewKey(data),[zoom,setZoom]=useViewState(key+'/zoom',1),[hover,setHover]=useViewState(key+'/hover',''),[available,setAvailable]=useState(680);const panel=useRef(null);
  const [mode,setMode]=useViewState(key+'/relations','issues');
  const {edges,observed,historical}=window.MonitorIntegrationModel.relationView(data.relations,mode);
  const unavailable=data.relationComparison?.eligible===false;
  const references=data.center.pilotReferences||[], relatedIds=new Set(references.flatMap(ref=>ref.links));
  const linked=(data.candidates||[]).filter(node=>node.id!==data.center.id&&relatedIds.has(node.id));
  useEffect(()=>{const node=panel.current;if(!node)return;const observer=new ResizeObserver(entries=>setAvailable(entries[0].contentRect.width));observer.observe(node);return()=>observer.disconnect();},[data.center?.id,edges.length]);
  const rows=Math.ceil(edges.length/2),compact=available<520,width=Math.max(220,available),gap=86,height=Math.max(330,rows*gap+(compact?145:75)),cx=width/2,cy=compact?53:height/2;
  useEffect(()=>{if(panel.current){panel.current.scrollTop=compact?0:Math.max(0,cy*zoom-panel.current.clientHeight/2);panel.current.scrollLeft=Math.max(0,(width*zoom-panel.current.clientWidth)/2);}},[data.center?.id,compact,height,zoom]);
  return <>
    {unavailable&&<p className="notice" role="status">비교 자료 부족 <span className="muted">관측된 연결은 계속 탐색할 수 있습니다.</span></p>}
    {!!observed.length&&<div className="inline-tools" aria-label="연결 표시 범위"><button aria-pressed={mode==='issues'} onClick={()=>setMode('issues')}>증가 연결</button><button aria-pressed={mode==='observed'} onClick={()=>setMode('observed')}>관측 연결 보기</button></div>}
    <div className="graph-head"><div><div className="selected-kind">{KINDS[data.center.kind]||'표현'}</div><h2>{data.center.label}</h2></div>{!!edges.length&&<div className="graph-controls" aria-label="관계도 크기"><button aria-label="관계도 축소" onClick={()=>setZoom(z=>Math.max(.65,z-.15))}>−</button><button aria-label="관계도 원래 크기" onClick={()=>setZoom(1)}>1:1</button><button aria-label="관계도 확대" onClick={()=>setZoom(z=>Math.min(1.75,z+.15))}>+</button></div>}</div>
    {edges.length?<div className="graph-window" ref={panel}><svg className="relation-graph" viewBox={`0 0 ${width} ${height}`} style={{width:width*zoom,height:height*zoom}} role="img" aria-label={`${data.center.label}의 ${mode==='observed'?'관측':'이슈'} 연결 ${edges.length}개`}>
      {edges.map((e,i)=>{const left=i%2===0,row=Math.floor(i/2),x=left?width*.22:width*.78,y=compact?145+row*gap:height/2+(row===0?0:Math.ceil(row/2)*(row%2?-gap:gap)),mid=(cx+x)/2,key=e.edgeId,tone=relationTone(e),name=relationName(e,data.center,edges.filter(x=>x.label===e.label).length>1),direction={positive:'긍정',negative:'부정',neutral:'중립'}[tone]||'중립';return <g key={key} data-tone={tone}>
        <path className={'link '+(hover===key?'edge-active':'')} d={compact?`M ${cx} ${cy+29} C ${cx} ${y-42} ${x} ${y-42} ${x} ${y}`:`M ${cx+(left?-53:53)} ${cy} C ${mid} ${cy} ${mid} ${y} ${x} ${y}`}/>
        {!compact&&<text className="edge-label" x={mid} y={y-12} textAnchor="middle">{e.itemLabel||e.relation||''}</text>}
        <g className="node" role="button" tabIndex="0" aria-label={`${name} (${direction}), 중심으로 이동`} onClick={()=>onSelect(e.other)} onKeyDown={ev=>{if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();onSelect(e.other);}}} onMouseEnter={()=>setHover(key)} onMouseLeave={()=>setHover('')} onFocus={()=>setHover(key)} onBlur={()=>setHover('')}>
          <circle className="issue-dot" cx={x} cy={y} r="4"/>
          <text className="node-title" x={x} y={y-16} textAnchor="middle" style={{fontSize:name.length>11?11:13}}>{name}</text>
          <text className="node-direction" x={x} y={y+22} textAnchor="middle">({direction})</text>
          <title>{name} ({direction})</title>
        </g>
      </g>;})}
      <rect x={cx-54} y={cy-29} width="108" height="58" rx="3" fill="#304c3c"/><text x={cx} y={cy-2} textAnchor="middle" fill="#fff" style={{fontSize:14,fontWeight:600}}>{data.center.label.length>10?data.center.label.slice(0,10)+'…':data.center.label}</text><text x={cx} y={cy+17} textAnchor="middle" fill="#c6d7bd" style={{fontSize:10}}>{numeric(data.center.now)}건</text>
    </svg></div>:<Empty>{unavailable?'현재 기간의 증가 여부를 판단할 비교 자료가 부족합니다.':'현재 이슈로 떠오른 연결은 확인되지 않았습니다.'}<br/>관측된 연결과 이전 기간의 연결은 아래에서 볼 수 있습니다.</Empty>}
    {!!edges.length&&<div className="graph-bottom"><span>{edges.length}개 {mode==='observed'?'관측':'이슈'} 연결</span>{mode==='observed'&&<span className="muted">연결의 존재를 표시합니다.</span>}</div>}
    {!!references.length&&<details className="relation-list" open><summary>착장·커뮤니티 참고 연결</summary>
      {references.map(ref=><p key={ref.path}>{ref.path}</p>)}
      {linked.map(node=><div className="relation-row" key={node.id}><button onClick={()=>onSelect(node.id)}>{node.label}</button></div>)}
    </details>}
    {mode!=='observed'&&<RelationList key={key} title="그 밖의 관측된 연결" edges={observed} center={data.center} onSelect={onSelect} expanded={!edges.length}/>}
    <RelationList title="이전 기간의 연결" edges={historical} center={data.center} onSelect={onSelect}/>
  </>;
}
function Discovery({data,onSelect,onNext}){
  const [search,setSearch]=useViewState('signals/search','');
  const term=search.trim().toLowerCase();
  const candidates=(data.candidates||[]).filter(x=>x.label.toLowerCase().includes(term));
  return <><div className="section-head"><h2>기간별 이슈</h2><span className="count">수집 반응 <b className="mono">{numeric(data.total)}</b>건</span></div>
    <div className="discovery"><aside className="issue-list">
      <div className="list-tools"><input className="search" value={search} onChange={e=>setSearch(e.target.value)} placeholder="이슈 이름 검색" aria-label="이슈 이름 검색"/></div>
      <div className="list-heading"><span>이슈</span><span>관심 문서</span></div>
      <div className="issue-scroll">{candidates.map(x=><button className="issue-row" key={x.id} onClick={()=>onSelect(x.id)} aria-pressed={data.center?.id===x.id}>
        <span><strong>{x.label}</strong><small>{KINDS[x.kind]||'표현'}{x.searchWatch?<span className="signal"> / 검색 관찰</span>:x.rankable?<span className="signal"> / 상승 후보</span>:x.now===1?' / 단건 관찰':''}</small></span>
        <span className="right">{numeric(x.now)}<small>{x.rankable&&x.percent!=null?`${x.percent>0?'+':''}${numeric(x.percent)}%`:''}</small></span>
      </button>)}{!candidates.length&&<Empty>{term?'일치하는 이슈가 없습니다.':'이 기간에 확인한 이슈가 없습니다.'}</Empty>}</div>
    </aside><article className="graph-panel">{data.center?<RelationGraph data={data} onSelect={onSelect}/>:<Empty>{data.candidates.length?'이슈 이름을 검색하면 단건 근거도 확인할 수 있습니다.':'이 기간에 확인한 이슈가 없습니다.'}</Empty>}</article></div>
    {data.center&&<div className="page-actions"><small>선택 이슈 <b>{data.center.label}</b></small><button className="button primary" onClick={onNext}>반응 검토 →</button></div>}
  </>;
}
function EditorialReferences({references}){
  if(!references.length)return null;
  return <section className="section"><h2>착장과 커뮤니티 근거</h2>{references.map(reference=><div className="proofs" key={reference.path}>
    <p>{reference.path}</p>{reference.qualification&&<p className="muted">{reference.qualification}</p>}
    {reference.evidence.map(q=><Proof key={q.document} q={{...q,reaction:q.role,before:q.claim+' — '}}/>)}
  </div>)}
  </section>;
}
function Reactions({data,params,onNext}){
  const key=viewKey(data),[filter,setFilter]=useViewState(key+'/reaction','all'),[page,setPage]=useViewState(key+'/page',0),[proof,setProof]=useState(null),[error,setError]=useState('');
  useEffect(()=>{const controller=new AbortController();setProof(null);setError('');api('/api/monitor/issues?'+new URLSearchParams({...params,center:data.center.id,reaction:filter,offset:String(page*20),limit:'20'}),{signal:controller.signal}).then(setProof).catch(e=>{if(!controller.signal.aborted)setError(e.message);});return()=>controller.abort();},[data.center.id,params.start,params.end,filter,page]);
  const references=[data.center.editorialReference,...(data.center.pilotReferences||[])].filter(Boolean);
  return <><EditorialReferences references={references}/><section className="section"><div className="section-head"><h2>어떤 반응인가</h2><small>관심 문서 {numeric(data.center.now)}건</small></div><ReactionStats data={data} selected={filter} onPick={id=>{if(id!==filter||page)setProof(null);setPage(0);setFilter(id);}}/><div className="section-head"><div className="inline-tools"><button aria-pressed={filter==='all'} onClick={()=>{if(filter!=='all'||page)setProof(null);setFilter('all');setPage(0);}}>전체 반응</button><span className="muted">{data.reactions.find(r=>r.id===filter)?.label||'전체'} {numeric(proof?.evidenceTotal??(filter==='all'?data.center.now:data.reactions.find(r=>r.id===filter)?.count))}건</span></div></div>{error?<p className="notice error" role="alert">{error}</p>:!proof?<div className="loading"><span className="spinner"/>근거를 불러오고 있습니다.</div>:proof.evidence?.length?<div className="proofs">{proof.evidence.map((q,i)=><Proof key={q.document+'/'+i} q={q}/>)}</div>:<Empty>해당 반응으로 판독된 문서가 없습니다.</Empty>}
      {proof&&<div className="page-actions"><button className="button" disabled={page===0} onClick={()=>setPage(p=>p-1)}>이전 문장</button><small>{page+1}쪽</small><button className="button" disabled={(page+1)*20>=(proof.evidenceTotal||0)} onClick={()=>setPage(p=>p+1)}>다음 문장</button></div>}</section><div className="page-actions"><button className="button primary" onClick={onNext}>확산 비교 →</button></div></>;
}
function DailyChart({series=[]}){
  if(!series.length)return <Empty>일별 자료가 없습니다.</Empty>;
  const w=820,h=235,l=38,t=18,b=34,max=Math.max(1,...series.map(x=>x.documents||x.count||0)),step=(w-l-12)/series.length;
  return <svg viewBox={`0 0 ${w} ${h}`} className="chart" role="img" aria-label="조회 기간까지 확인된 일별 관심 문서 수">
    {[0,.5,1].map(f=><g key={f}><line x1={l} x2={w-10} y1={h-b-f*(h-b-t)} y2={h-b-f*(h-b-t)} stroke="#e5e9df"/><text x={l-7} y={h-b-f*(h-b-t)+4} textAnchor="end">{numeric(Math.round(f*max))}</text></g>)}
    {series.map((x,i)=>{const n=x.documents||x.count||0,bh=n/max*(h-b-t);return <rect className="bar" key={x.day} x={l+i*step+1} y={h-b-bh} width={Math.max(1,step-3)} height={Math.max(n?1:0,bh)}><title>{x.day}: {numeric(n)}건, 작성자 {numeric(x.authors)}명</title></rect>;})}
    <text x={l} y={h-6}>{series[0].day}</text><text x={w-10} y={h-6} textAnchor="end">{series[series.length-1].day}</text>
  </svg>;
}
function ComparablePeriod({data}){
  const scope=data.comparableScope,c=data.center;if(!scope)return null;
  const periods=scope.periods||[],counts=[c.comparableNow,c.comparablePrevious,c.comparableBaseline];
  return <section className="section"><div className="section-head"><h2>같은 수집 구간의 변화</h2><span className="signal">{c.rankable?'상승 후보':'관찰'}</span></div><div className="table-wrap"><table><thead><tr><th>비교 항목</th>{[2,1,0].map(i=><th key={i}>{periods[i]?.start}<br/>{periods[i]?.end}</th>)}</tr></thead><tbody><tr><td>{c.label} 관심 문서</td>{[2,1,0].map(i=><td key={i}>{numeric(counts[i])}건</td>)}</tr><tr><td>같은 구간의 수집 문서</td>{[2,1,0].map(i=><td key={i}>{numeric(periods[i]?.documents)}건</td>)}</tr><tr><td>관심 문서 비중</td>{[2,1,0].map(i=><td key={i}>{periods[i]?.documents?numeric(Math.round(1000*counts[i]/periods[i].documents)/10)+'%':'미집계'}</td>)}</tr></tbody></table></div><details className="notice"><summary>상승 후보의 계산 근거</summary><p>같은 수집 방식과 출처가 유지된 구간에서 이전 두 구간보다 관심 문서 수와 비중이 함께 늘었는지 확인합니다. 후보 표시는 검토할 대상을 고르는 시범 기준이며 확산 확정은 아닙니다.</p>{scope.excludedPartialDay&&<p>{scope.excludedPartialDay}은 수집 중이므로 비교에서는 각 구간의 같은 요일을 제외했습니다. 선택 기간의 전체 관심량에는 확보된 반응이 포함됩니다.</p>}</details></section>;
}
function SearchInterest({interest}){
  if(!interest)return null;
  return <section className="section"><div className="section-head"><h2>Google 검색 관심</h2><small>{interest.scope}</small></div>
    {interest.status!=='available'?<p className="muted">‘{interest.query}’ · {interest.status==='insufficient'?'표시할 주간 지수 없음':'주간 지수 미확보'}</p>:<>
      <p>‘{interest.query}’ · {interest.latestWeek} 주차까지 · 상대 지수 0–100</p>
      {interest.currentMean!=null&&<p>직전 4주 {numeric(interest.previousMean)} → 최근 4주 {numeric(interest.currentMean)}{interest.percent!=null&&<strong> ({interest.percent>0?'+':''}{numeric(interest.percent)}%)</strong>}</p>}
      <details><summary>주간 지수</summary><div className="table-wrap"><table><thead><tr><th>주 시작일</th><th>관심 지수</th></tr></thead><tbody>{interest.points.map(p=><tr key={p.week}><td>{p.week}</td><td>{p.value??'자료 없음'}</td></tr>)}</tbody></table></div></details>
    </>}
  </section>;
}
function Diffusion({data,onNext}){const c=data.center,source=c.sourceDistribution||data.sourceDistribution||[];return <>
  <SearchInterest interest={c.searchInterest}/>
  {data.relationComparison?.eligible===false&&<section className="section"><h2>연결 증가 비교 기간</h2><p className="notice">비교 자료 부족 · {data.relationComparison.reason} 관측된 연결은 연결 탐색에서 계속 볼 수 있습니다.</p><div className="table-wrap"><table><thead><tr><th>기간</th><th>시작</th><th>끝</th></tr></thead><tbody>{data.relationComparison.periods.map((p,i)=><tr key={i}><td>{['선택 기간','직전 기간','그 이전 기간'][i]}</td><td>{p.start}</td><td>{p.end}</td></tr>)}</tbody></table></div></section>}
  <section className="section"><div className="section-head"><h2>관심의 변화</h2><span className="count">고유 문서 수</span></div><DailyChart series={c.series||data.series}/><p className="chart-note">{data.end}까지 확보한 문서로 계산</p></section>
  <ComparablePeriod data={data}/>
  <section className="section"><div className="section-head"><h2>전체 관측 문서</h2>{data.comparable&&c.percent!=null?<strong className="signal mono">{c.percent>0?'+':''}{numeric(c.percent)}%</strong>:<small>기간별 현황</small>}</div><div className="table-wrap"><table><thead><tr><th>비교 항목</th><th>{data.previousStart}<br/>{data.previousEnd}</th><th>{data.start}<br/>{data.end}</th></tr></thead><tbody>{[['관심 문서',c.previous,c.now,'건'],['식별 작성자',c.previousAuthors,c.authors,'명'],['원글',c.previousRoots,c.roots,'개'],['출처',c.previousSources,c.sources,'곳'],['수집 문서',data.previousTotal,data.total,'건']].map(([label,a,b,u])=><tr key={label}><td>{label}</td><td>{a==null?'미집계':numeric(a)+u}</td><td>{b==null?'미집계':numeric(b)+u}</td></tr>)}</tbody></table></div>{!data.comparable&&<details className="notice"><summary>비교 근거 확인</summary><p>{text(data.coverageReason)||'두 기간의 수집 범위가 같다고 확인되지 않아 증가율을 계산하지 않았습니다.'}</p></details>}</section>
  <div className="two-up"><section className="section"><h2 style={{marginBottom:20}}>반응이 모인 곳</h2><div className="plain-metrics"><div className="metric"><span>가장 큰 원글의 비중</span><strong>{c.largestRootShare==null?'미집계':(c.largestRootShare>0&&c.largestRootShare<.001?'0.1% 미만':numeric(Math.round(c.largestRootShare*1000)/10)+'%')}</strong></div><div className="metric"><span>이번 기간 작성자</span><strong>{numeric(c.authors)}<small>명</small></strong></div><div className="metric"><span>이번 기간 원글</span><strong>{numeric(c.roots)}<small>개</small></strong></div></div></section><section className="section"><h2 style={{marginBottom:14}}>출처별 관심 문서</h2>{source.length?<div className="table-wrap"><table><thead><tr><th>출처</th><th>직전</th><th>이번</th></tr></thead><tbody>{source.map(s=><tr key={s.source}><td>{s.source}</td><td>{numeric(s.previous)}</td><td>{numeric(s.now)}</td></tr>)}</tbody></table></div>:<Empty>집계된 출처 분포가 없습니다.</Empty>}</section></div><div className="page-actions"><button className="button primary" onClick={onNext}>심층분석으로 →</button></div>
  </>;}
function History({onOpen,refreshKey}){const [data,setData]=useState(null),[error,setError]=useState('');useEffect(()=>{const controller=new AbortController();api('/api/monitor/analyses',{signal:controller.signal}).then(setData).catch(e=>{if(!controller.signal.aborted)setError(e.message);});return()=>controller.abort();},[refreshKey]);return <section className="section"><div className="section-head"><h2>이슈별 분석 기록</h2><small>{numeric(data?.runs?.length)}건</small></div>{error?<p className="notice error" role="alert">{error}</p>:!data?<div className="loading"><span className="spinner"/>기록을 불러오고 있습니다.</div>:!data.runs?.length?<Empty>아직 실행한 심층분석이 없습니다.<br/>초기 신호에서 이슈를 선택하면 이 화면에서 분석할 수 있습니다.</Empty>:data.runs.map(r=><button className="run-row" key={r.id} onClick={()=>onOpen(r)}><span><strong>{r.label||r.center}</strong><small>{r.start} ~ {r.end}</small></span><span className="verdict" data-verdict={r.verdict}>{VERDICTS[r.verdict]||STATUS[r.status]||r.status}</span><span className="muted">결과 보기 →</span></button>)}</section>;}
function Product({p,index}){return <article className="product"><span className="rank">{index===0?'01 / 가장 유사':String(index+1).padStart(2,'0')}</span>{(p.image||p.imageUrl||p.image_url)&&<img loading="lazy" src={p.image||p.imageUrl||p.image_url} alt={p.name||'상품'} onError={e=>{e.currentTarget.style.display='none';}}/>}<small style={{display:'block',marginTop:8}}>{p.brand} {p.itemLabel||p.item||p.category}</small><h3>{p.name||p.title}</h3><p>{text(p.reason||p.matchReason)||'선택 이슈와 아래 상품 특징이 일치합니다.'}</p><p>{(p.matchedFeatures||p.features||[]).map(text).filter(Boolean).join(', ')}</p>{(p.quote||p.evidence)&&<p>“{text(p.quote||p.evidence)}”</p>}<p className="mono">{p.sku||p.id}{Number.isFinite(p.score)?` / 유사도 ${p.score.toFixed(3)}`:''}</p></article>;}
const analysisRequests=new Map();
function useAnalysisRun({data,params,run,setRun}){
  const [error,setError]=useState(''),[busy,setBusy]=useState(false);
  const generation=useRef(0),busyRef=useRef(false),latest=useRef({params,center:data.center.id});
  latest.current={params,center:data.center.id};
  const scope={...params,center:data.center.id},key=window.MonitorIntegrationModel.scopeKey(scope);
  function accept(next){if(window.MonitorIntegrationModel.matchesRun(next,{...latest.current.params,center:latest.current.center})){setRun(next);return true;}return false;}
  useEffect(()=>{generation.current++;setError('');setBusy(false);busyRef.current=false;return()=>{generation.current++;};},[key]);
  useEffect(()=>{if(!run?.id||!window.MonitorIntegrationModel.matchesRun(run,scope))return;try{localStorage.setItem(key,run.id);}catch(_){}},[key,run?.id]);
  useEffect(()=>{
    if(busyRef.current||run?.questions)return;
    let id=run?.id;if(!id){try{id=localStorage.getItem(key);}catch(_){}}
    if(!id)return;
    const controller=new AbortController(),token=generation.current;
    api('/api/monitor/analysis?id='+encodeURIComponent(id),{signal:controller.signal}).then(next=>{
      if(controller.signal.aborted||token!==generation.current)return;
      if(!accept(next)){try{localStorage.removeItem(key);}catch(_){}setError('현재 선택과 다른 분석입니다. 검증 기록에서 다시 열어 주세요.');}
    }).catch(e=>{if(!controller.signal.aborted&&token===generation.current){try{localStorage.removeItem(key);}catch(_){}setError(e.message);}});
    return()=>controller.abort();
  },[key,run?.id]);
  useEffect(()=>{
    if(!activeRun(run))return;
    const controller=new AbortController();let timer;
    const poll=async()=>{try{const next=await api('/api/monitor/analysis?id='+encodeURIComponent(run.id),{signal:controller.signal});if(controller.signal.aborted)return;if(!accept(next))return;setError('');if(activeRun(next))timer=setTimeout(poll,1000);}catch(e){if(!controller.signal.aborted){setError(e.message);timer=setTimeout(poll,3000);}}};
    timer=setTimeout(poll,500);return()=>{controller.abort();clearTimeout(timer);};
  },[key,run?.id,run?.status]);
  async function execute(action='start'){
    if(busyRef.current)return;
    const token=++generation.current;busyRef.current=true;setBusy(true);setError('');
    try{
      const requestKey=key+':'+action;
      if(!analysisRequests.has(requestKey)){
        const body=action==='start'?scope:{id:run.id,...(action==='resume'?{retryFailed:'true'}:{})};
        const promise=action==='refresh'?api('/api/monitor/analysis?id='+encodeURIComponent(run.id)):api('/api/monitor/analysis'+(action==='start'?'':'/'+action),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
        analysisRequests.set(requestKey,promise);promise.finally(()=>analysisRequests.delete(requestKey)).catch(()=>{});
      }
      const next=await analysisRequests.get(requestKey);
      if(token===generation.current)accept(next);
    }catch(e){if(token===generation.current)setError(e.message);}finally{if(token===generation.current){busyRef.current=false;setBusy(false);}}
  }
  return {error,busy,execute};
}
function analysisText(value,run){let result=text(value);Object.entries(run?.displayLabels||{}).sort((a,b)=>b[0].length-a[0].length).forEach(([id,label])=>{if(id!==label)result=result.split(id).join(label);});return result;}
function AnalysisResult({run,onProducts,full=false}){
  if(!completed(run))return null;
  if(!full)return <section className="section result-compact"><div className="section-head"><div><small>분석 결과</small><h3>{run.verdict==='CONFIRM'?(run.claimKind==='growth'?'관심 증가 확인':'관측 주장 확인'):VERDICTS[run.verdict]||'판정 없음'}</h3></div><button className="button primary" onClick={onProducts}>5번에서 종합 결과 보기 →</button></div><details><summary>정확한 판정 범위</summary><p>{analysisText(run.claim,run)}</p></details></section>;
  return <section className="section analysis-result"><div className="result-header"><div><small>{full?run.label+' 분석 결과':'최종 판정'}</small><div className="result-verdict verdict" data-verdict={run.verdict}>{run.verdict==='CONFIRM'?(run.claimKind==='growth'?'관심 증가 확인':'관측 주장 확인'):VERDICTS[run.verdict]||'판정 없음'}</div></div><small>{run.start} ~ {run.end}</small></div>
    {run.claim&&<h3 className="result-claim">{analysisText(run.claim,run)}</h3>}<p className="result-reason">{analysisText(run.reason,run)}</p>
    {run.limitations&&<div className="result-limit"><strong>아직 확인되지 않은 점</strong><p>{analysisText(run.limitations,run)}</p></div>}
    {full&&<div className="result-evidence-grid">{[['지지 근거',run.supportEvidence],['반대 근거',run.counterEvidence]].map(([label,proofs])=><details key={label}><summary>{label} {proofs?.length||0}개</summary>{(proofs||[]).map((q,i)=><Proof key={q.id||i} q={q}/>)}</details>)}</div>}
    <details className="result-recheck"><summary>다시 검토할 조건</summary><p>{analysisText(run.falsifier,run)}</p><small>집계 {numeric(run.documents)}문서 / 인용 표본 {numeric(run.sampledDocuments)}문서</small></details>
    {onProducts&&<div className="page-actions"><button className="button primary" onClick={onProducts}>5번에서 종합 결과 보기 →</button></div>}
  </section>;
}
function Analysis({data,params,run,setRun,onProducts}){
  const [config,setConfig]=useState(null),[configError,setConfigError]=useState('');
  const center=data.center,{error,busy,execute}=useAnalysisRun({data,params,run,setRun});
  useEffect(()=>{const c=new AbortController();api('/api/monitor/analysis?configuration=1',{signal:c.signal}).then(setConfig).catch(e=>{if(!c.signal.aborted)setConfigError(e.message);});return()=>c.abort();},[]);
  const stopped=['failed','cancelled','interrupted'].includes(run?.status),resumable=stopped&&run.canResume;
  return <><section className="section"><div className="section-head"><div><small className="selected-kind">선택 이슈</small><h2>{center.label} 심층분석</h2></div><div className="analysis-top">{activeRun(run)?<button className="button" disabled={busy||run.cancel_requested} onClick={()=>execute('cancel')}>{busy?'중단 요청 중…':'분석 중단'}</button>:<button className="button primary" disabled={!center.analysisEligible||!center.now||config?.configured!==true||busy} onClick={()=>execute(completed(run)?'refresh':resumable?'resume':'start')}>{busy?'처리 중…':resumable?'이어서 분석':completed(run)?'저장 결과 다시 확인':'분석 실행'}</button>}</div></div><p className="analysis-period">{params.start} — {params.end}</p>
    {!center.analysisEligible&&<p className="notice">{center.analysisReason||'의미가 정리된 브랜드나 구체 속성을 선택하면 심층분석할 수 있습니다.'}</p>}
    {config?.configured===false&&center.analysisEligible&&<p className="notice">분석 서비스 설정이 필요합니다. 저장 근거 탐색은 사용할 수 있습니다.</p>}
    {!center.now&&<p className="notice">선택 기간에 이 이슈의 수집 근거가 없습니다.</p>}{configError&&<p className="notice error" role="alert">{configError}</p>}{error&&<p className="notice error" role="alert">{error}</p>}
    {stopped&&<p className="notice error" role="alert">{text(run.error||run.reason)||STATUS[run.status]}</p>}
  </section>
  <AnalysisResult run={run} onProducts={onProducts}/>
  <QuestionBoard run={run}/>
  {!run?.trace?.length&&!!run?.questions?.length&&<details className="history-fold"><summary>이전 방식의 질문별 기록</summary><section className="section">{run.questions.map((q,i)=><details className="question" key={q.id||i}><summary>{q.question||q.title}</summary><p>{text(q.summary||q.answer)}</p>{q.evidence?.map((e,j)=><Proof key={e.id||j} q={typeof e==='string'?{quote:e}:e}/>)}</details>)}</section></details>}
  </>;
}
function ProductRecommendations({data,params,run,setRun,onAnalysis}){
  const [extra,setExtra]=useState({}),generation=useRef(0);
  const {error}=useAnalysisRun({data,params,run,setRun});
  const canProducts=completed(run)&&['CONFIRM','HOLD'].includes(run.verdict),products=canProducts?(run.products||[]):[],categories=canProducts?(run.productGroups||run.categories||[]):[];
  useEffect(()=>{generation.current++;setExtra({});return()=>{generation.current++;};},[run?.id,data.center.id,params.start,params.end]);
  async function expand(category,more=false){
    const key=typeof category==='string'?category:category.id||category.item||category.label,prior=extra[key],token=generation.current;
    if(prior?.loading||prior&&!more&&!prior.error)return;
    const rows=more?(prior?.products||[]):[];setExtra(x=>({...x,[key]:{...prior,loading:true,error:''}}));
    try{const response=await api('/api/monitor/products?'+new URLSearchParams({analysis:run.id,category:key,offset:String(rows.length),limit:'20'}));if(token===generation.current)setExtra(x=>({...x,[key]:{...response,products:[...rows,...response.products]}}));}
    catch(e){if(token===generation.current)setExtra(x=>({...x,[key]:{...prior,loading:false,error:e.message}}));}
  }
  return <><AnalysisResult run={run} full/><section className="section"><div className="section-head"><div><small>{data.center.label}</small><h2>{run?.verdict==='HOLD'?'보류 이슈의 참고 상품':'분석에 연결된 내부 상품'}</h2></div><button className="button" onClick={onAnalysis}>4번 검증 기록 →</button></div>{error&&<p className="notice error" role="alert">{error}</p>}{canProducts?<><p className="product-context">{run.verdict==='HOLD'?'보류 판단을 유지한 참고 상품입니다. ':''}{run.query?`상품 검색 조건: ${run.query}`:'확인된 선택 이슈와 상품 특징으로 비교했습니다.'}</p>{products.length?<div className="products">{products.slice(0,5).map((p,i)=><Product key={p.sku||p.id||i} p={p} index={i}/>)}</div>:<Empty>{text(run.productReason)||'필수 조건을 확인할 수 있는 상품이 없습니다.'}</Empty>}{categories.map(c=>{const key=typeof c==='string'?c:c.id||c.item||c.label,info=extra[key];return <details className="category-products" key={key} onToggle={e=>{if(e.currentTarget.open)expand(c);}}><summary>{typeof c==='string'?c:c.label||c.item||key} 상품 펼치기</summary><div className="products">{(info?.products||[]).map((p,i)=><Product key={p.sku||p.id||i} p={p} index={i}/>)}</div>{info?.loading&&<p className="notice">조회 중…</p>}{info?.error&&<p className="notice error">{info.error}</p>}{info&&!info.loading&&((info.products?.length||0)<info.count||info.error)&&<button className="button" onClick={()=>expand(c,true)}>{info.error?'다시 조회':'상품 더 보기'}</button>}</details>;})}</>:<Empty>{activeRun(run)?'4번에서 이슈를 검증하고 있습니다.':run?.verdict==='REJECT'?'기각된 이슈의 상품 추천은 열리지 않습니다.':'4번에서 분석을 완료하면 확인된 특징에 맞는 상품을 볼 수 있습니다.'}</Empty>}</section></>;
}
