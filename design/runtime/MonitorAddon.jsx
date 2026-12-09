// Bundled with the existing graph and analysis components in one module scope.
const bridge=window.__monitorIntegration||(window.__monitorIntegration={
  state:{params:startScope(),data:null,error:'',loading:false,run:null,product:null},listeners:new Set(),version:0,
  publish(patch){this.state={...this.state,...patch};this.listeners.forEach(fn=>fn(this.state));},
  async load(params){
    this.controller?.abort();const controller=new AbortController();this.controller=controller;
    const version=++this.version;this.publish({params,data:null,error:'',loading:true});
    const q=new URLSearchParams(location.search);Object.entries(params).forEach(([k,v])=>q.set(k,v));history.replaceState(null,'','?'+q);
    try{const data=await api('/api/monitor/issues?'+new URLSearchParams(params),{signal:controller.signal});
      if(version===this.version)this.publish({data,loading:false});
    }catch(e){if(!controller.signal.aborted&&version===this.version)this.publish({error:e.message,loading:false});}
  },
  choose(id){this.publish({run:null,product:null});this.load({...this.state.params,center:id});},
  productChoice(product){this.publish({product,run:null});},
  openRun(run){this.publish({product:null,run});this.load({dataset:run.dataset||'all',center:typeof run.center==='object'?run.center.id:run.center,start:run.start,end:run.end});}
});
if(!bridge.events){
  bridge.events=true;
  window.addEventListener('monitor-open-run',e=>bridge.openRun(e.detail));
  window.addEventListener('monitor-select',e=>bridge.choose(e.detail));
  window.addEventListener('monitor-product',e=>bridge.productChoice(e.detail));
}
function useMonitor(){
  const [state,setState]=useState(bridge.state);
  useEffect(()=>{bridge.listeners.add(setState);setState(bridge.state);if(!bridge.state.data&&!bridge.state.loading&&!bridge.state.error)bridge.load(bridge.state.params);return()=>bridge.listeners.delete(setState);},[]);
  return state;
}
function ProductIssueChoice({product,onChoose,onExplore}){
  const [result,setResult]=useState(null),[error,setError]=useState('');
  useEffect(()=>{const c=new AbortController();setResult(null);setError('');
    const params=product.brand?{name:product.name,brand:product.brand}:{attribute:product.name};
    api('/api/monitor/product-issues?'+new URLSearchParams(params),{signal:c.signal}).then(setResult).catch(e=>{if(!c.signal.aborted)setError(e.message);});return()=>c.abort();
  },[product.name,product.brand]);
  return <section className="section"><div className="section-head"><h2>분석할 브랜드와 속성</h2><button className="button" onClick={onExplore}>이슈 탐색</button></div><p className="muted">{product.brand} {product.name}</p>
    {error?<p className="notice error" role="alert">{error}</p>:!result?<div className="loading">상품의 속성을 확인하고 있습니다.</div>:result.issues.length?result.issues.map(n=><button key={n.id} className="choice-row" onClick={()=>onChoose(n.id)}><span><strong>{n.label}</strong><small>{KINDS[n.kind]||'속성'} / {n.evidence}</small></span><span>선택 →</span></button>):<Empty>이 상품에서 분석 가능한 브랜드나 구체 속성을 확인하지 못했습니다.<br/>초기 신호에서 이슈를 탐색할 수 있습니다.</Empty>}
  </section>;
}
function MonitorAddon({mode='signals',showList=true,productName,onList,onAnalysis,onExplore,onHistory,onProducts,onAnalyses,onCatalog}){
  const state=useMonitor(),{params,data,error,loading,run,product}=state;
  const [tab,setTab]=useViewState('signals/tab','connections');const callbacks=useRef({onList,onAnalyses});callbacks.current={onList,onAnalyses};
  useEffect(()=>{if(data)callbacks.current.onList?.(data.candidates||[]);},[data]);
  useEffect(()=>{if(mode!=='history'&&mode!=='actions')return;const c=new AbortController();
    api('/api/monitor/analyses',{signal:c.signal}).then(result=>callbacks.current.onAnalyses?.(result.runs.filter(r=>r.resultKind==='external_api'))).catch(e=>{if(!c.signal.aborted)callbacks.current.onAnalyses?.([{id:'history-error',label:'목록을 불러오지 못했습니다',status:'failed',reason:e.message}]);});return()=>c.abort();
  },[mode,run?.id,run?.status]);
  function select(id){setTab('connections');bridge.choose(id);}
  function goAnalysis(){if(data?.center){bridge.publish({product:null});onAnalysis?.();}}
  function openRun(r){bridge.openRun(r);onAnalysis?.();}
  function setRun(next){if(next&&!window.MonitorIntegrationModel.matchesRun(next,{...bridge.state.params,center:bridge.state.data?.center?.id||bridge.state.params.center}))return;bridge.publish({run:next});}
  function period(e){e.preventDefault();const form=new FormData(e.currentTarget);bridge.publish({run:null});bridge.load({...params,center:data?.center?.id||params.center,start:String(form.get('start')),end:String(form.get('end'))});}
  function openCatalog(){const key=viewKey(data);for(const [field,value] of [['focus',''],['item',''],['page',0]])window.MonitorIntegrationModel.writeView('catalog/'+key+'/'+field,value);bridge.publish({catalog:{key,params:{...params,center:data.center.id},source:{...data.center}}});onCatalog?.();}
  if(mode==='catalog')return <div className="monitor-addon" data-mode="catalog"><MonitorCatalog context={state.catalog} onReturn={onExplore}/></div>;
  if(mode==='catalog-entry')return <div className="monitor-addon catalog-entry"><button className="button" onClick={()=>{for(const [field,value] of [['focus',''],['search',''],['item',''],['page',0]])window.MonitorIntegrationModel.writeView('catalog/overview/'+field,value);bridge.publish({catalog:null});onCatalog?.();}}>온톨로지 상품 지도 →</button></div>;
  if(mode==='product')return product&&product.name===productName?<div className="monitor-addon" data-mode="actions"><ProductIssueChoice product={product} onChoose={id=>{bridge.choose(id);onAnalysis?.();}} onExplore={onExplore}/></div>:null;
  return <div className="monitor-addon" data-mode={mode} data-inline-list={String(showList)}>
    {mode==='signals'&&<><div className="addon-toolbar"><form className="dates" key={params.start+params.end} onSubmit={period}><label>반응 조회 시작<input type="date" name="start" required defaultValue={params.start}/></label><label>반응 조회 끝<input type="date" name="end" required defaultValue={params.end}/></label><button className="button">기간 적용</button></form>{data?.center&&<button className="button primary" disabled={!data.center.analysisEligible} onClick={goAnalysis}>4번에서 심층분석 →</button>}</div>
      <div className="addon-tabs" role="tablist" aria-label="이슈 검토">{[['connections','연결 탐색'],['reactions','반응 검토'],['diffusion','확산 비교']].map(([id,label])=><button key={id} role="tab" aria-selected={tab===id} disabled={id!=='connections'&&!data?.center} onClick={()=>setTab(id)}>{label}</button>)}</div>{data?.center&&<CatalogLink data={data} onOpen={openCatalog}/>}</>}
    {(mode==='history'||mode==='actions')&&product?<ProductIssueChoice product={product} onChoose={id=>{bridge.choose(id);onAnalysis?.();}} onExplore={onExplore}/>:
      error?<p className="notice error" role="alert">{error}<button className="button" onClick={()=>bridge.load(params)}>다시 조회</button></p>:
      loading||!data?<div className="loading"><span className="spinner"/>수집 반응을 불러오고 있습니다.</div>:
      mode==='history'?<><div className="addon-toolbar"><span/><button className="button" onClick={onExplore}>초기 신호에서 선택</button></div>{data.center?<Analysis key={data.center.id+params.start+params.end} data={data} params={params} run={run} setRun={setRun} onProducts={onProducts}/>:<Empty>초기 신호에서 분석할 브랜드나 속성을 선택하세요.</Empty>}{showList&&<details className="history-fold"><summary>분석 목록</summary><History onOpen={openRun} refreshKey={run?.id+run?.status}/></details>}</>:
      mode==='actions'?data.center?<ProductRecommendations key={data.center.id+params.start+params.end} data={data} params={params} run={run} setRun={setRun} onAnalysis={onAnalysis||onHistory}/>:<Empty>초기 신호에서 분석할 브랜드나 속성을 선택하세요.</Empty>:
      tab==='connections'?<Discovery data={data} onSelect={select} onNext={()=>setTab('reactions')}/>:
      !data.center?<Empty>이슈를 선택하세요.</Empty>:<><div className="context-strip"><strong>{data.center.label}</strong><button className="button text" onClick={()=>setTab('connections')}>연결 탐색으로</button></div>{tab==='reactions'?<Reactions data={data} params={params} onNext={()=>setTab('diffusion')}/>:<Diffusion data={data} onNext={goAnalysis}/>}</>}
  </div>;
}
module.exports={MonitorAddon};
