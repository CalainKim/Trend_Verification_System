function catalogCount(n){return n==null?'미집계':numeric(n)+'개';}
function useCatalog(params,revision=0){
  const [result,setResult]=useState(null),[error,setError]=useState('');
  const query=new URLSearchParams(params).toString();
  useEffect(()=>{const c=new AbortController();setResult(null);setError('');
    api('/api/monitor/catalog?'+query,{signal:c.signal}).then(setResult).catch(e=>{if(!c.signal.aborted)setError(e.message);});
    return()=>c.abort();},[query,revision]);
  return [result,error];
}
function CatalogLink({data,onOpen}){
  const [result,error]=useCatalog({center:data.center.id,start:data.start,end:data.end,dataset:data.dataset,limit:'1'},bridge.state.catalogRevision||0);
  return <div className="catalog-link"><span>연결 상품 <strong>{error?'조회 실패':result?catalogCount(result.selection.count):'조회 중'}</strong></span>
    <button className="button" onClick={onOpen}>지도 보기 →</button></div>;
}
function CatalogGraph({data,focus,onPick}){
  const [page,setPage]=useState(0),[zoom,setZoom]=useViewState('catalog/zoom',1);
  const canvas=useRef(null),[available,setAvailable]=useState(680);
  useEffect(()=>{const node=canvas.current;if(!node)return;const observer=new ResizeObserver(entries=>setAvailable(entries[0].contentRect.width));observer.observe(node);return()=>observer.disconnect();},[]);
  useEffect(()=>setPage(0),[focus]);
  const byId=new Map(data.nodes.map(n=>[n.id,n])),selected=byId.get(focus);
  const width=Math.max(360,available),cx=width/2,left=width*.16,right=width*.84,nodeWidth=Math.min(174,width*.29);
  let placed=[],links=[],pages=1;
  if(!selected){
    const groups=data.nodes.filter(n=>n.kind==='group'),axes=data.nodes.filter(n=>n.kind==='axis');
    groups.forEach((n,i)=>placed.push({...n,x:cx,y:175+i*145}));
    axes.forEach((n,i)=>placed.push({...n,x:i%2?right:left,y:35+Math.floor(i/2)*52}));
    for(const g of groups)for(const a of axes){
      if(data.nodes.some(n=>n.axis===a.id.slice(5)&&n.groups?.includes(g.id.slice(6))))links.push({source:g.id,target:a.id});
    }
  }else{
    const connections=data.edges.filter(e=>e.source===focus||e.target===focus),neighbors=[...new Set(connections.map(e=>e.source===focus?e.target:e.source))].map(id=>byId.get(id)).filter(Boolean);
    pages=Math.max(1,Math.ceil(neighbors.length/24));
    const slice=neighbors.slice(page*24,page*24+24),rows=Math.ceil(slice.length/2);
    placed=[{...selected,x:cx,y:Math.max(160,rows*31)}];
    slice.forEach((n,i)=>placed.push({...n,x:i%2?right:left,y:50+Math.floor(i/2)*62}));
    const visible=new Set(placed.map(n=>n.id));links=connections.filter(e=>visible.has(e.source)&&visible.has(e.target));
  }
  const positions=new Map(placed.map(n=>[n.id,n])),height=Math.max(440,...placed.map(n=>n.y+65));
  return <div className="catalog-graph-wrap"><div className="page-actions"><button className="button" onClick={()=>onPick('')}>전체 분류</button><span className="muted">{selected?.label||'품목군과 속성 분류'}</span><div className="inline-tools"><button aria-label="지도 축소" onClick={()=>setZoom(z=>Math.max(.65,z-.15))}>−</button><button onClick={()=>setZoom(1)}>1:1</button><button aria-label="지도 확대" onClick={()=>setZoom(z=>Math.min(2,z+.15))}>+</button></div></div>
    <div className="catalog-graph-scroll" ref={canvas}><svg className="catalog-graph" viewBox={`0 0 ${width} ${height}`} style={{width:width*zoom,height:height*zoom}} role="img" aria-label="상품 온톨로지 분류 지도">
      {links.map((e,i)=>{const a=positions.get(e.source),b=positions.get(e.target);return <path key={i} d={`M${a.x} ${a.y} C${(a.x+b.x)/2} ${a.y} ${(a.x+b.x)/2} ${b.y} ${b.x} ${b.y}`} className={'catalog-wire '+(e.kind==='applies'?'scope-wire':'')}/>;})}
      {placed.map(n=><g key={n.id} role="button" tabIndex="0" aria-label={`${n.label}, 고유 상품 ${catalogCount(n.count)}`} className="catalog-node" data-kind={n.kind} data-selected={focus===n.id} onClick={()=>onPick(n.id)} onKeyDown={e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();onPick(n.id);}}}>
        <rect x={n.x-nodeWidth/2} y={n.y-23} width={nodeWidth} height="48" rx="8"/><text x={n.x} y={n.y-3} textAnchor="middle" style={{fontSize:width<600?12:15}}>{n.label}</text><text className="catalog-node-count" x={n.x} y={n.y+14} textAnchor="middle">{catalogCount(n.count)}</text>
      </g>)}
    </svg></div>
    {pages>1&&<div className="page-actions"><button className="button" disabled={!page} onClick={()=>setPage(p=>p-1)}>이전 연결</button><span>{page+1} / {pages}</span><button className="button" disabled={page+1>=pages} onClick={()=>setPage(p=>p+1)}>다음 연결</button></div>}
  </div>;
}
function CatalogRegistration({data,source,onSaved}){
  const [mode,setMode]=useState('existing'),[name,setName]=useState(source?.label||''),[definition,setDefinition]=useState(''),[target,setTarget]=useState(''),[axis,setAxis]=useState('detail'),[groups,setGroups]=useState([]),[items,setItems]=useState([]),[error,setError]=useState(''),[saving,setSaving]=useState(false);
  const attributes=data.nodes.filter(n=>n.kind==='attribute'&&!n.local&&!n.aggregate),scopeItems=data.nodes.filter(n=>n.kind==='item'&&n.groups.some(g=>groups.includes(g)));
  async function submit(e){e.preventDefault();if(saving)return;setSaving(true);setError('');
    try{const node=attributes.find(n=>n.id===target);const result=await api('/api/monitor/catalog/register',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:data.revision,name,definition,conceptId:mode==='existing'?target:null,axis:mode==='existing'?node?.axis:axis,groups:mode==='existing'?node?.groups:groups,requiresItems:mode==='existing'?node?.requires:items,sourceId:source?.id||''})});onSaved(result);}
    catch(e){setError(e.message);}finally{setSaving(false);}
  }
  return <details className="catalog-register"><summary>새 표현 연결</summary><form onSubmit={submit}>
    <label>발견한 표현<input required maxLength="100" value={name} onChange={e=>setName(e.target.value)}/></label>
    <label>연결 방식<select value={mode} onChange={e=>setMode(e.target.value)}><option value="existing">기존 개념의 표기로 연결</option><option value="new">새 속성 등록</option></select></label>
    {mode==='existing'?<label>기존 속성<select required value={target} onChange={e=>setTarget(e.target.value)}><option value="">개념 선택</option>{attributes.map(n=><option key={n.id} value={n.id}>{n.label} / {data.axes[n.axis]} / {n.groups.map(g=>data.groups[g]).join(', ')}</option>)}</select></label>:<>
      <label>속성 분류<select value={axis} onChange={e=>setAxis(e.target.value)}>{Object.entries(data.axes).filter(([id])=>id!=='item').map(([id,label])=><option key={id} value={id}>{label}</option>)}</select></label>
      <fieldset><legend>적용 품목군</legend>{Object.entries(data.groups).map(([id,label])=><label className="catalog-check" key={id}><input type="checkbox" checked={groups.includes(id)} onChange={e=>{setGroups(gs=>e.target.checked?[...gs,id]:gs.filter(g=>g!==id));setItems([]);}}/>{label}</label>)}</fieldset>
      {!!scopeItems.length&&<fieldset><legend>특정 품목만 적용 (미선택 시 품목군 전체)</legend>{scopeItems.map(n=><label className="catalog-check" key={n.id}><input type="checkbox" checked={items.includes(n.id)} onChange={e=>setItems(v=>e.target.checked?[...v,n.id]:v.filter(i=>i!==n.id))}/>{n.label}</label>)}</fieldset>}
    </>}
    <label>확인한 의미와 연결 이유<textarea required maxLength="2000" value={definition} onChange={e=>setDefinition(e.target.value)}/></label>
    {error&&<p className="notice error" role="alert">{error}</p>}<button className="button" disabled={saving}>{saving?'저장 중':'연결 저장'}</button>
  </form></details>;
}
function MonitorCatalog({context,onReturn}){
  const key=context?.key||'overview';
  const [focus,setFocus]=useViewState('catalog/'+key+'/focus',''),[search,setSearch]=useViewState('catalog/'+key+'/search',''),[item,setItem]=useViewState('catalog/'+key+'/item',''),[page,setPage]=useViewState('catalog/'+key+'/page',0),[revision,setRevision]=useState(bridge.state.catalogRevision||0),[message,setMessage]=useState('');
  const [data,error]=useCatalog({...context?.params,node:focus,item,offset:String(page*12),limit:'12'},revision);
  function pick(id){setFocus(id);setItem('');setPage(0);}
  if(error)return <p role="alert" className="notice error">{error}<button className="button" onClick={()=>setRevision(r=>r+1)}>다시 조회</button></p>;
  if(!data)return <div className="loading">상품 지도를 불러오고 있습니다.</div>;
  const effective=focus||(data.mapping.targets.length>1?data.mapping.source:data.mapping.targets[0])||'',selected=data.nodes.find(n=>n.id===effective);
  const found=search.trim()?data.nodes.filter(n=>(n.label+' '+(n.aliases||[]).join(' ')).toLowerCase().includes(search.trim().toLowerCase())):[];
  const registered=data.registry.find(g=>g.conceptId===effective||'local-leaf/'+g.id===effective);
  return <><div className="section-head"><div><h2>온톨로지 상품 지도</h2><span className="muted">전체 고유 상품 {catalogCount(data.total)} / 속성 연결 {catalogCount(data.tagged)}</span></div>{context?.source&&<button className="button" onClick={onReturn}>← {context.source.label} 초기 신호</button>}</div>
    {!data.available&&<p className="notice">상품 DB를 불러오지 못했습니다. 분류 구조는 탐색할 수 있습니다.</p>}
    {message&&<p className="notice" role="status">{message}</p>}
    <div className="catalog-search"><input className="search" aria-label="지도 태그 검색" placeholder="품목이나 속성 검색" value={search} onChange={e=>setSearch(e.target.value)}/>{!!search.trim()&&<div className="catalog-search-results">{found.map(n=><button key={n.id} onClick={()=>{pick(n.id);setSearch('');}}>{n.label} <small>{[n.groups?.map(g=>data.groups[g]).join(', '),catalogCount(n.count)].filter(Boolean).join(' / ')}</small></button>)}{!found.length&&<span>등록된 개념이 없습니다. 아래에서 새 표현을 연결할 수 있습니다.</span>}</div>}</div>
    {data.mapping.basis==='related_only'&&!focus&&<p className="notice">인물이나 상품명에는 상품 수를 직접 귀속하지 않습니다. 근거로 연결된 속성을 선택하세요.</p>}
    {data.mapping.basis==='unresolved'&&!focus&&<p className="notice">이 표현의 상품 연결은 미집계입니다. 기존 개념에 연결하거나 새 속성으로 등록할 수 있습니다.</p>}
    {!!data.mapping.related.length&&!focus&&<div className="catalog-pills">{data.mapping.related.map(id=><button className="button" key={id} onClick={()=>pick(id)}>{data.nodes.find(n=>n.id===id)?.label||id}</button>)}</div>}
    {data.mapping.targets.length>1&&!focus&&<div className="catalog-pills">{data.mapping.targets.map(id=><button className="button" key={id} onClick={()=>pick(id)}>{data.nodes.find(n=>n.id===id)?.label} / {data.nodes.find(n=>n.id===id)?.groups?.map(g=>data.groups[g]).join(', ')}</button>)}</div>}
    <div className="catalog-layout"><CatalogGraph data={data} focus={effective} onPick={id=>{if(!id&&context?.source){bridge.publish({catalog:{...context,params:{},key:context.key.endsWith('-all')?context.key:context.key+'-all'}});}pick(id);}}/><aside className="catalog-details">
      <h3>{selected?.label||'전체 상품'}</h3><strong className="catalog-total">{catalogCount(data.selection.count)}</strong>
      <small>고유 상품</small>{selected?.definition&&<p>{selected.definition}</p>}
      {!!selected?.groups?.length&&<p>적용 품목군: {selected.groups.map(g=>data.groups[g]).join(', ')}</p>}
      {!!selected?.requires?.length&&<p>적용 품목: {selected.requires.map(id=>data.nodes.find(n=>n.id===id)?.label||id).join(', ')}</p>}
      {!!selected?.parts?.length&&<p>적용 부위: {selected.parts.join(', ')}</p>}
      {!!data.distribution.length&&<div className="catalog-distribution">{data.distribution.map(n=><button key={n.id} aria-pressed={item===n.id} onClick={()=>{setItem(item===n.id?'':n.id);setPage(0);}}><span>{n.label}</span><strong>{catalogCount(n.count)}</strong></button>)}</div>}
      {item&&<button className="button" onClick={()=>{setItem('');setPage(0);}}>품목 필터 해제</button>}
      <CatalogRegistration key={key} data={data} source={data.mapping.basis==='unresolved'?context?.source:null} onSaved={r=>{bridge.publish({catalogRevision:r.revision});setRevision(r.revision);pick(r.id);setMessage('표현 연결을 저장했습니다.');}}/>
      {!!registered?.history?.length&&<details className="catalog-history"><summary>등록 이력 ({registered.history.length})</summary>{registered.history.map((h,i)=><p key={i}><time>{h.at}</time><br/>{h.after?.name} / {h.after?.definition}</p>)}</details>}
    </aside></div>
    <section className="section"><div className="section-head"><h3>연결된 상품</h3><span className="muted">저장된 카탈로그 기준</span></div>{data.selection.status==='uncomputed'?<Empty>상품 근거가 아직 연결되지 않아 미집계입니다.</Empty>:!data.products.length?<Empty>현재 분류에 연결된 상품이 없습니다.</Empty>:<div className="catalog-products">{data.products.map(p=><article key={p.sku}><small>{p.itemLabel} / {p.sku}</small><h4>{p.name}</h4><details><summary>저장된 분류 근거</summary>{p.evidence.length?p.evidence.map(e=><p key={e.id}><strong>{e.label}</strong> — {e.quote}<br/><small>{e.id}</small></p>):<p>세부 속성 근거는 없습니다. 품목 분류: {p.itemLabel}</p>}</details></article>)}</div>}
      {data.selection.count>12&&<div className="page-actions"><button className="button" disabled={!page} onClick={()=>setPage(p=>p-1)}>이전 상품</button><span>{page+1}쪽</span><button className="button" disabled={(page+1)*12>=data.selection.count} onClick={()=>setPage(p=>p+1)}>다음 상품</button></div>}
    </section></>;
}
