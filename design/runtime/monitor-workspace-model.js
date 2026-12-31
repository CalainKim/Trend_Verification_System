/* v9 navigation is independent from the five backend review responsibilities. */
(function(root){
  const menus=[
    {group:'탐지',value:'list',label:'급상승 상품',icon:'rise'},
    {group:'탐지',value:'alerts',label:'알림',icon:'bell'},
    {group:'검증',value:'trend',label:'유형과 상품 (1차)',icon:'trend'},
    {group:'검증',value:'bench',label:'지금 유행 (2차)',icon:'layers'},
    {group:'검증',value:'ledger',label:'검증 기록',icon:'check'},
    {group:'보고',value:'weekly',label:'주간 요약',icon:'doc'},
    {group:'보고',value:'settings',label:'기준 설정',icon:'settings'}
  ];
  function route(search){
    const q=new URLSearchParams(search),stage=q.get('stage');
    const legacy={1:['list','connections'],2:['trend','reactions'],3:['trend','diffusion'],4:['ledger','connections'],5:['bench','connections']};
    const old=legacy[stage]||['list','connections'];
    return {view:menus.some(m=>m.value===q.get('view'))?q.get('view'):old[0],
      detail:['connections','reactions','diffusion'].includes(q.get('detail'))?q.get('detail'):old[1],
      run:q.get('run')||''};
  }
  function url(params,state){
    return '?'+new URLSearchParams({...params,view:state.view,detail:state.detail,...(state.run?{run:state.run}:{})});
  }
  function scopeRuns(runs,params){
    return runs.filter(r=>r.start===params.start&&r.end===params.end&&(r.dataset||'all')===(params.dataset||'all'));
  }
  function matchesRun(run,params){
    const center=typeof run.center==='object'?run.center?.id:run.center;
    return center===params.center&&run.start===params.start&&run.end===params.end&&(run.dataset||'all')===(params.dataset||'all');
  }
  function summary(data,runs,params){
    const relevant=scopeRuns(runs,params),latest=new Map();
    // History is newest first; one issue contributes one current result.
    relevant.forEach(r=>{if(!latest.has(r.center))latest.set(r.center,r);});
    const finished=[...latest.values()].filter(r=>['completed','complete','done','succeeded'].includes(r.status));
    return {documents:data.total||0,candidates:(data.candidates||[]).filter(n=>n.rankable),
      eligible:(data.candidates||[]).filter(n=>n.analysisEligible),runs:relevant,
      verdicts:Object.fromEntries(['CONFIRM','HOLD','REJECT'].map(v=>[v,finished.filter(r=>r.verdict===v).length]))};
  }
  root.MonitorWorkspaceModel={menus,route,url,scopeRuns,summary,matchesRun};
})(typeof window==='undefined'?globalThis:window);
