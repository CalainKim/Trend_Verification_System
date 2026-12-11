// Render only persisted execution states. Motion follows real state changes.
function QuestionBoard({run,catalog=[]}){
  const [selected,setSelected]=useState(''),[expanded,setExpanded]=useState(true),[follow,setFollow]=useState(true),[geometry,setGeometry]=useState({width:0,height:0,edges:[]});
  const canvas=useRef(null),nodes=useRef(new Map()),viewport=useRef(null);
  const [zoom,setZoom]=useState(null),[viewWidth,setViewWidth]=useState(600);
  const trace=run?.trace||[],rows=trace.filter(q=>!['pending','skipped'].includes(q.status));
  const levels=window.MonitorIntegrationModel.questionLevels(rows);
  const naturalWidth=Math.max(420,...levels.map(level=>level.length*210+Math.max(0,level.length-1)*28+100));
  const scale=zoom??Math.min(1,Math.max(.2,(viewWidth-24)/naturalWidth));
  const live=trace.find(q=>['running','checking','draft'].includes(q.status));
  const fallback=rows[rows.length-1]?.id;
  const focused=rows.find(q=>q.id===(follow?fallback:selected))||rows[0];
  const statusName={draft:'답변 초안',running:'답변 중',checking:'근거 대조 중',completed:'검토 완료',unresolved:'미확인',failed:'중단'};
  const phases={prepared:'분석 준비 중',analysis:'근거를 읽고 질문을 연결하고 있습니다',verification:'답변과 원문을 독립적으로 대조하고 있습니다',products:'확인한 특징으로 내부 상품을 비교하고 있습니다',completed:'검토 완료',failed:'분석 중단',cancelled:'분석 취소',interrupted:'연결 중단'};
  const signature=rows.map(q=>[q.id,q.status,(q.parentIds||q.dependsOn||[]).join(',')].join(':')).join('|');
  useEffect(()=>{setSelected('');setFollow(true);setZoom(null);},[run?.id]);
  useEffect(()=>{
    const view=viewport.current;if(!view||!expanded)return;
    const measure=()=>setViewWidth(view.clientWidth);
    const observer=new ResizeObserver(measure);observer.observe(view);measure();
    return()=>observer.disconnect();
  },[expanded]);
  useEffect(()=>{
    const area=canvas.current;if(!area||!expanded)return;
    const measure=()=>{
      const edges=[];
      rows.forEach(q=>{
        const node=nodes.current.get(q.id);if(!node)return;
        const to={left:node.offsetLeft,top:node.offsetTop,width:node.offsetWidth,height:node.offsetHeight};
        to.right=to.left+to.width;to.bottom=to.top+to.height;
        (q.parentIds||q.dependsOn||[]).forEach(parent=>{
          const fromNode=nodes.current.get(parent);if(!fromNode)return;
          const from={left:fromNode.offsetLeft,top:fromNode.offsetTop,width:fromNode.offsetWidth,height:fromNode.offsetHeight};
          from.right=from.left+from.width;from.bottom=from.top+from.height;
          const x1=from.left+from.width/2,y1=from.bottom,x2=to.left+to.width/2,y2=to.top;
          // Skip-level links go around intervening cards, never through their text.
          const long=to.top-from.bottom>100,lane=naturalWidth-16-(edges.length%4)*6;
          const path=long?`M ${x1} ${y1} V ${y1+18} H ${lane-8} Q ${lane} ${y1+18} ${lane} ${y1+26} V ${y2-26} Q ${lane} ${y2-18} ${lane-8} ${y2-18} H ${x2} V ${y2}`:null;
          edges.push({key:parent+'-'+q.id,source:parent,target:q.id,x1,y1,x2,y2,path,active:q.status!=='pending'&&q.status!=='skipped',reason:q.selectionReason||''});
        });
      });
      setGeometry({width:area.scrollWidth,height:area.scrollHeight,edges});
    };
    const observer=new ResizeObserver(measure);observer.observe(area);nodes.current.forEach(el=>observer.observe(el));
    const frame=requestAnimationFrame(measure);
    return()=>{observer.disconnect();cancelAnimationFrame(frame);};
  },[signature,run?.id,expanded,naturalWidth]);
  useEffect(()=>{
    if(!follow||!focused||!expanded||!activeRun(run))return;
    const frame=requestAnimationFrame(()=>{
      const node=nodes.current.get(focused.id),view=viewport.current;if(!node||!view)return;
      const bounds=node.getBoundingClientRect(),windowBounds=view.getBoundingClientRect();
      if(bounds.top<windowBounds.top+20||bounds.bottom>windowBounds.bottom-20){
        const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        view.scrollTo({top:view.scrollTop+bounds.top-windowBounds.top-70,left:Math.max(0,view.scrollLeft+bounds.left-windowBounds.left-(view.clientWidth-bounds.width)/2),behavior:reduced?'instant':'smooth'});
      }
    });return()=>cancelAnimationFrame(frame);
  },[focused?.id,follow,expanded]);
  return <details className="question-board" open={expanded} onToggle={e=>setExpanded(e.currentTarget.open)}>
    <summary className="qb-heading"><span><strong>분기 지도</strong><small>{rows.length?`검토 질문 ${rows.length}개`:'답변에 따라 질문이 연결됩니다'}</small></span><span className="qb-toggle">{expanded?'접기 −':'펼치기 +'}</span></summary>
    <div className="qb-toolbar"><div className="qb-announcement" aria-live="polite">{run?phases[run.phase]||STATUS[run.status]:'분석을 실행하면 실제 답변과 연결 근거가 여기에 쌓입니다.'}</div>{!!rows.length&&<div className="qb-zoom"><button aria-label="지도 축소" onClick={()=>setZoom(Math.max(.2,scale-.15))}>−</button><button onClick={()=>setZoom(null)} title="같은 단계의 질문을 한 화면에 맞추기">전체</button><button aria-label="지도 확대" onClick={()=>setZoom(Math.min(1.5,scale+.15))}>+</button></div>}</div>
    <div className="qb-body">
      <div className="qb-map-window" ref={viewport} tabIndex="0" aria-label="질문 분기 지도">
        {!rows.length?<div className="qb-start"><span className={activeRun(run)?'spinner':''}/><strong>{run?'첫 답변을 기다리고 있습니다':'아직 실행한 질문이 없습니다'}</strong></div>:<div className="qb-stage" style={{width:naturalWidth*scale,height:geometry.height*scale}}><div className="qb-canvas" ref={canvas} style={{width:naturalWidth,transform:`scale(${scale})`}}>
          <svg className="qb-wires" width={geometry.width} height={geometry.height} aria-hidden="true">{geometry.edges.map(e=><path key={e.key} data-selected={focused?.id===e.target||focused?.id===e.source} d={e.path||`M ${e.x1} ${e.y1} C ${e.x1} ${e.y1+(e.y2-e.y1)*.5} ${e.x2} ${e.y2-(e.y2-e.y1)*.5} ${e.x2} ${e.y2}`}/>)}</svg>
          {levels.map((level,i)=><div className="qb-level" key={i}>{level.map(q=><button key={q.id} ref={el=>el?nodes.current.set(q.id,el):nodes.current.delete(q.id)} className="qb-node" data-status={q.status} aria-pressed={focused?.id===q.id} onClick={()=>{setSelected(q.id);setFollow(false);}}><span className="qb-node-state"><span aria-hidden="true">{q.status==='completed'?'✓':q.status==='unresolved'?'?':'○'}</span>{statusName[q.status]||q.status}</span><strong>{q.title}</strong></button>)}</div>)}
        </div></div>}
      </div>
      <aside className="qb-inspector" aria-label="질문의 답과 연결 근거">
        {focused?<><div className="qb-inspector-top"><span>{statusName[focused.status]}</span>{activeRun(run)&&!follow&&<button className="button text" onClick={()=>setFollow(true)}>최근 답변 따라가기</button>}</div><div className="qb-inspector-content"><h3>{focused.title}</h3>
          {focused.selectionReason&&<div className="qb-why"><small>{focused.parentIds?.length?'이 질문으로 이어진 이유':'확인할 이유'}</small><p>{analysisText(focused.selectionReason,run)}</p></div>}
          <p className="qb-detail-answer">{analysisText(focused.summary,run)||'답변을 기다리고 있습니다.'}</p>
          {focused.reviewReason&&<p className="qb-review" data-status={focused.status}>{analysisText(focused.reviewReason,run)}</p>}
          {focused.gap&&<p className="qb-gap">필요한 근거: {focused.gap}</p>}
          {!!focused.evidence?.length&&<details className="qb-evidence"><summary>원문 근거 {focused.evidence.length}개</summary>{focused.evidence.map((q,i)=><Proof key={q.id||i} q={q}/>)}</details>}
        </div></>:<div className="qb-inspector-empty">질문을 선택하면 답과 근거를 볼 수 있습니다.</div>}
      </aside>
    </div>
  </details>;
}
