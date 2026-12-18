/* v9's navigation, explorer, document tabs and token system with monitor APIs. */
const WM=window.MonitorWorkspaceModel;
const DETAIL_TABS=[['connections','연결 탐색'],['reactions','반응 검토'],['diffusion','확산 비교']];
function useWorkspaceResource(url,revision){
  const [state,setState]=useState({data:null,error:'',loading:true});
  useEffect(()=>{const c=new AbortController();setState({data:null,error:'',loading:true});
    api(url,{signal:c.signal}).then(data=>{if(!c.signal.aborted)setState({data,error:'',loading:false});})
      .catch(e=>{if(!c.signal.aborted)setState({data:null,error:e.message,loading:false});});
    return()=>c.abort();
  },[url,revision]);
  return state;
}
function ResourceStatus({resource}){
  return resource.error?<p className="notice error" role="alert">{resource.error}</p>:resource.loading?<div className="loading" role="status"><span className="spinner"/>불러오는 중…</div>:null;
}
function IssueTable({rows,onSelect,empty='현재 상승 후보가 없습니다.'}){
  if(!rows.length)return <Empty>{empty}</Empty>;
  return <div className="table-wrap"><table className="issue-table"><thead><tr><th>이슈</th><th>분류</th><th>관심 문서</th><th>변화</th><th></th></tr></thead><tbody>{rows.map(n=><tr key={n.id}>
    <td><button className="issue-link" onClick={()=>onSelect(n.id)}>{n.label}</button></td><td>{KINDS[n.kind]||'표현'}</td><td className="mono">{numeric(n.now)}건</td>
    <td className="mono">{n.rankable&&n.percent!=null?<span className="signal">+{numeric(n.percent)}%</span>:n.rankable?'관심 증가':'관찰'}</td>
    <td><button className="button text" aria-label={`${n.label} 연결 보기`} onClick={()=>onSelect(n.id)}>연결 보기 →</button></td>
  </tr>)}</tbody></table></div>;
}
function WorkspaceExplorer({view,data,search,setSearch,selected,onChoose,onClose,mode,setMode}){
  const term=search.trim().toLowerCase();
  const rows=(data?.candidates||[]).filter(n=>(view!=='bench'||n.analysisEligible)&&(view!=='list'||mode==='all'||n.rankable)&&n.label.toLowerCase().includes(term));
  const groups=[...new Set(rows.map(n=>KINDS[n.kind]||'표현'))];
  return <aside className="v9-explorer" aria-label="이슈 탐색 패널">
    <div className="explorer-title"><strong>{WM.menus.find(m=>m.value===view)?.label}</strong><button aria-label="탐색 패널 닫기" onClick={onClose}>‹</button></div>
    <div className="explorer-search"><input value={search} onChange={e=>setSearch(e.target.value)} placeholder="이슈 이름 검색" aria-label="이슈 이름 검색"/></div>
    {view==='list'&&<div className="segmented explorer-filter"><button aria-pressed={mode==='rising'} onClick={()=>setMode('rising')}>상승 후보</button><button aria-pressed={mode==='all'} onClick={()=>setMode('all')}>전체</button></div>}
    <div className="explorer-scroll">{!data?<p className="empty">자료를 불러오는 중…</p>:!rows.length?<Empty>일치하는 이슈가 없습니다.</Empty>:view==='trend'?groups.map(kind=><details key={kind} open className="explorer-group"><summary>{kind}<small>{rows.filter(n=>(KINDS[n.kind]||'표현')===kind).length}</small></summary>{rows.filter(n=>(KINDS[n.kind]||'표현')===kind).map(n=><ExplorerRow key={n.id} node={n} selected={selected} onChoose={onChoose}/>)}</details>):rows.map(n=><ExplorerRow key={n.id} node={n} selected={selected} onChoose={onChoose}/>)}</div>
  </aside>;
}
function ExplorerRow({node:n,selected,onChoose}){return <button className="explorer-row" aria-pressed={selected===n.id} onClick={()=>onChoose(n.id)}><span><strong>{n.label}</strong><small>{KINDS[n.kind]||'표현'}</small></span><span className="mono">{numeric(n.now)}</span></button>;}
function WorkspaceAlerts({data,history,params,onChoose,onOpen}){
  const rising=(data.candidates||[]).filter(n=>n.rankable),runs=WM.scopeRuns(history.data?.runs||[],params);
  return <><section className="section"><div className="section-head"><h2>관심 증가 후보</h2><small>{rising.length}개 이슈</small></div>
    {rising.length?rising.map(n=><button className="event-row" key={n.id} onClick={()=>onChoose(n.id)}><span className="event-icon">↗</span><span><strong>{n.label}</strong><small>{KINDS[n.kind]||'표현'} / {data.start} ~ {data.end}</small></span><span className="mono">{numeric(n.now)}건</span><span>→</span></button>):<Empty>조회 기간에 새로 검토할 상승 후보가 없습니다.</Empty>}
  </section><section className="section"><div className="section-head"><h2>분석 처리 알림</h2></div><ResourceStatus resource={history}/>{!history.loading&&!history.error&&(runs.length?runs.map(r=><button className="event-row" key={r.id} onClick={()=>onOpen(r)}><span className="event-icon">✓</span><span><strong>{r.label}</strong><small>{r.start} ~ {r.end}</small></span><span className="verdict" data-verdict={r.verdict}>{VERDICTS[r.verdict]||STATUS[r.status]||r.status}</span><span>→</span></button>):<Empty>이 조회 기간의 분석 처리 기록이 없습니다.</Empty>)}</section></>;
}
function WorkspaceWeekly({data,history,params,onChoose}){
  const summary=WM.summary(data,history.data?.runs||[],params),[copied,setCopied]=useState('');
  const reports=[['수집 반응',summary.documents,'건'],['상승 후보',summary.candidates.length,'개'],['분석 가능한 이슈',summary.eligible.length,'개']];
  const resultText=history.loading?'분석 기록을 불러오는 중입니다.':history.error?'분석 기록을 불러오지 못했습니다.':`확정 ${summary.verdicts.CONFIRM}개, 보류 ${summary.verdicts.HOLD}개, 기각 ${summary.verdicts.REJECT}개`;
  const prose=`${params.start} ~ ${params.end}\n수집 반응 ${numeric(summary.documents)}건에서 상승 후보 ${summary.candidates.length}개를 확인했습니다.\n${summary.candidates.map(n=>n.label).join(', ')||'상승 후보 없음'}\n같은 조회 기간의 이슈별 최신 분석: ${resultText}`;
  async function copy(){try{await navigator.clipboard.writeText(prose);setCopied('복사했습니다.');}catch{setCopied('복사하지 못했습니다. 요약 문장을 직접 선택해 주세요.');}}
  return <><div className="overview-metrics">{reports.map(([label,count,unit])=><div key={label}><span>{label}</span><strong>{numeric(count)}<small>{unit}</small></strong></div>)}</div>
    <section className="section"><div className="section-head"><h2>조회 기간 요약</h2><button className="button" onClick={copy}>요약 복사</button></div><p className="summary-copy">{prose}</p>{copied&&<p className="muted" role="status">{copied}</p>}</section>
    <section className="section"><div className="section-head"><h2>검토할 이슈</h2></div><IssueTable rows={summary.candidates} onSelect={onChoose}/></section></>;
}
function WorkspaceSettings(){
  const state=useWorkspaceResource('/api/monitor/settings',0);
  if(state.loading||state.error)return <ResourceStatus resource={state}/>;
  return <><section className="section"><div className="section-head"><h2>현재 적용 기준</h2><small>서버에서 적용 중</small></div><dl className="settings-list">{state.data.rules.map(r=><div key={r.label}><dt>{r.label}</dt><dd>{r.value}</dd></div>)}</dl></section>
    <section className="section"><div className="section-head"><h2>심층분석 연결</h2><span className="connection-status">{state.data.analysis.configured?'연결됨':'설정 필요'}</span></div><dl className="settings-list"><div><dt>분석 제공자</dt><dd>{state.data.analysis.provider||'미설정'}</dd></div><div><dt>모델</dt><dd>{state.data.analysis.model||'미설정'}</dd></div></dl>{!state.data.analysis.configured&&<p className="notice">서버의 분석 서비스 설정이 필요합니다. 연결 탐색과 저장된 반응 조회는 사용할 수 있습니다.</p>}</section></>;
}
function MonitorWorkspace(){
  const [route,setRoute]=useState(()=>WM.route(location.search)),[params,setParams]=useState(startScope),[draft,setDraft]=useState(startScope);
  const [data,setData]=useState(null),[error,setError]=useState(''),[run,setRun]=useState(()=>{const id=WM.route(location.search).run;return id?{id}:null;});
  const [search,setSearch]=useState(''),[mode,setMode]=useState('rising'),[sideOpen,setSideOpen]=useState(()=>window.innerWidth>760),[tip,setTip]=useState('');
  const [opened,setOpened]=useState(()=>[WM.route(location.search).view]);
  const request=useRef(0),scroll=useRef(null);
  const historyState=useWorkspaceResource('/api/monitor/analyses',route.view+':'+(run?.status||''));
  const explorer=['list','trend','bench'].includes(route.view),menu=WM.menus.find(m=>m.value===route.view);
  useEffect(()=>{const c=new AbortController(),version=++request.current;setData(null);setError('');
    api('/api/monitor/issues?'+new URLSearchParams(params),{signal:c.signal}).then(next=>{if(version===request.current&&!c.signal.aborted)setData(next);}).catch(e=>{if(!c.signal.aborted)setError(e.message);});return()=>c.abort();
  },[params]);
  useEffect(()=>{if(!data)return;history.replaceState(null,'',WM.url({...params,center:data.center?.id||params.center},{...route,run:run?.id||''}));},[params,data,route,run?.id]);
  function navigate(view,detail=route.detail){setRoute(r=>({...r,view,detail}));setOpened(t=>t.includes(view)?t:[...t,view]);setTip('');scroll.current?.scrollTo({top:0});}
  function choose(id,target='trend'){
    if(id!==data?.center?.id){setRun(null);setParams(p=>({...p,center:id}));}
    navigate(target,'connections');if(window.innerWidth<=760)setSideOpen(false);
  }
  function openRun(r){setRun(r);setParams({dataset:r.dataset||'all',center:typeof r.center==='object'?r.center.id:r.center,start:r.start,end:r.end});setDraft(d=>({...d,start:r.start,end:r.end}));navigate('bench');}
  function applyPeriod(e){e.preventDefault();const values=new FormData(e.currentTarget),start=String(values.get('start')),end=String(values.get('end'));setDraft(d=>({...d,start,end}));setRun(null);setParams(p=>({...p,center:data?.center?.id||p.center,start,end}));}
  function closeTab(view){const next=opened.filter(v=>v!==view);setOpened(next);if(route.view===view)setRoute(r=>({...r,view:next[next.length-1]||'list'}));}
  useEffect(()=>{function shortcut(e){if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='b'){e.preventDefault();setSideOpen(v=>!v);}}window.addEventListener('keydown',shortcut);return()=>window.removeEventListener('keydown',shortcut);},[]);
  const navGroups=['탐지','검증','보고'].map(label=>({label,children:WM.menus.filter(m=>m.group===label)}));
  const showTip=e=>setTip(e.target.closest('[data-tip]')?.dataset.tip||'');
  const scopeData=data?{...params,center:data.center?.id||params.center}:params;
  const rising=(data?.candidates||[]).filter(n=>n.rankable),filtered=(mode==='rising'?rising:data?.candidates||[]).filter(n=>n.label.toLowerCase().includes(search.toLowerCase().trim()));
  let content;
  if(route.view==='ledger')content=<History onOpen={openRun}/>;
  else if(route.view==='settings')content=<WorkspaceSettings/>;
  else if(error)content=<p className="notice error" role="alert">{error}</p>;
  else if(!data)content=<div className="loading" role="status"><span className="spinner"/>저장된 반응을 불러오고 있습니다.</div>;
  else if(route.view==='list')content=<><div className="section-head"><h2>기간별 상승 이슈</h2><span className="count">수집 반응 <b className="mono">{numeric(data.total)}</b>건</span></div><section className="section"><div className="section-head"><div className="segmented"><button aria-pressed={mode==='rising'} onClick={()=>setMode('rising')}>상승 후보 {rising.length}</button><button aria-pressed={mode==='all'} onClick={()=>setMode('all')}>전체 {data.candidates.length}</button></div></div><IssueTable rows={filtered} onSelect={choose}/></section></>;
  else if(route.view==='alerts')content=<WorkspaceAlerts data={data} history={historyState} params={params} onChoose={choose} onOpen={openRun}/>;
  else if(route.view==='weekly')content=<WorkspaceWeekly data={data} history={historyState} params={params} onChoose={choose}/>;
  else if(!data.center)content=<Empty>이 기간에 확인한 이슈가 없습니다. 기간을 바꾸거나 탐색 패널에서 이슈를 선택하세요.</Empty>;
  else if(route.view==='bench')content=<><div className="selected-issue"><div><small>{KINDS[data.center.kind]||'표현'}</small><h2>{data.center.label}</h2></div><button className="button" onClick={()=>navigate('trend')}>1차 결과</button></div><Analysis key={data.center.id+params.start+params.end} data={data} params={scopeData} run={run} setRun={setRun} onHistory={()=>navigate('ledger')}/></>;
  else content=<><div className="selected-issue"><div><small>{KINDS[data.center.kind]||'표현'}</small><h2>{data.center.label}</h2></div><button className="button primary" disabled={!data.center.analysisEligible||!data.center.now} title={data.center.analysisEligible?'선택 이슈 심층분석':data.center.analysisReason} onClick={()=>navigate('bench')}>2차 심층분석 →</button></div>
    <div className="detail-tabs" role="tablist" aria-label="이슈 검토">{DETAIL_TABS.map(([id,label])=><button role="tab" key={id} aria-selected={route.detail===id} onClick={()=>navigate('trend',id)}>{label}</button>)}</div>
    {route.detail==='connections'?<section className="section connection-panel"><RelationGraph data={data} onSelect={choose}/></section>:route.detail==='reactions'?<Reactions data={data} params={scopeData} onNext={()=>navigate('trend','diffusion')}/>:<Diffusion data={data} onNext={()=>navigate('bench')}/>}</>;
  return <div className="v9-workbench"><div className="v9-body"><nav className="v9-rail" aria-label="작업 공간" onMouseOver={showTip} onMouseLeave={()=>setTip('')} onFocus={showTip} onBlur={()=>setTip('')}>
    <button className="v9-logo" aria-label="트렌드 시그널 시작 화면" onClick={()=>navigate('list')}>TC</button><window.MonitorNavigation groups={navGroups} active={route.view} onSelect={v=>{if(v===route.view&&explorer)setSideOpen(o=>!o);else navigate(v);}}/>
    <span className="rail-spacer"/><button className="rail-toggle" aria-label="탐색 패널 전환" title="탐색 패널 전환 (Ctrl+B)" onClick={()=>setSideOpen(o=>!o)}>⇥</button>
    {tip&&<div className="nav-tooltip" role="tooltip">{tip}</div>}
  </nav>
    {sideOpen&&explorer&&<WorkspaceExplorer view={route.view} data={data} search={search} setSearch={setSearch} selected={data?.center?.id} onChoose={id=>choose(id,route.view==='bench'?'bench':'trend')} onClose={()=>setSideOpen(false)} mode={mode} setMode={setMode}/>}
    <main className="v9-main"><div className="document-tabs" role="tablist" aria-label="열린 화면">
      {explorer&&!sideOpen&&<button className="show-explorer" aria-label="탐색 패널 열기" onClick={()=>setSideOpen(true)}>›</button>}
      {opened.map(view=><div className="document-tab" key={view} data-active={view===route.view}><button role="tab" aria-selected={view===route.view} onClick={()=>navigate(view)}>{WM.menus.find(m=>m.value===view).label}</button>{opened.length>1&&<button className="close-tab" aria-label={`${WM.menus.find(m=>m.value===view).label} 탭 닫기`} onClick={()=>closeTab(view)}>×</button>}</div>)}
    </div>
    <div className="workspace-toolbar"><div className="breadcrumb"><span>{menu.group}</span><span>/</span><h1>{menu.label}</h1></div><form className="dates" onSubmit={applyPeriod}><label>시작일<input type="date" name="start" aria-label="시작일" required value={draft.start} onInput={e=>setDraft(d=>({...d,start:e.target.value}))} onChange={e=>setDraft(d=>({...d,start:e.target.value}))}/></label><span className="date-separator">—</span><label>종료일<input type="date" name="end" aria-label="종료일" required value={draft.end} onInput={e=>setDraft(d=>({...d,end:e.target.value}))} onChange={e=>setDraft(d=>({...d,end:e.target.value}))}/></label><button className="button" type="submit">조회</button></form></div>
    <div className="v9-content" ref={scroll}>{content}</div></main></div>
    <footer className="v9-status"><span>트렌드 시그널 검증 시스템</span><span>{data?`${data.start} ~ ${data.end}`:'조회 중'}</span></footer>
  </div>;
}
window.MonitorWorkspace=MonitorWorkspace;
