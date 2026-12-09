(function(root){
  function matchesRun(run, params){
    const center=typeof run?.center==='object'?run.center.id:run?.center;
    return !!run&&center===params.center&&run.start===params.start&&run.end===params.end&&(run.dataset||'all')===(params.dataset||'all');
  }
  function scopeKey(params){return 'monitor-analysis-v3:'+JSON.stringify([params.dataset||'all',params.center,params.start,params.end]);}
  function questionRows(catalog=[],trace=[],all=false){
    const recorded=new Map(trace.map(q=>[q.id,q]));
    const entries=catalog.map(q=>({...q,...recorded.get(q.id),status:recorded.get(q.id)?.status||'pending'}));
    trace.forEach(q=>{if(!entries.some(x=>x.id===q.id))entries.push(q);});
    return entries.filter(q=>all||!['pending','skipped'].includes(q.status));
  }
  function questionLevels(rows){
    const byId=new Map(rows.map(q=>[q.id,q])),levels=new Map();
    function depth(q,path=new Set()){
      if(levels.has(q.id))return levels.get(q.id);
      if(path.has(q.id))return 0;
      const next=new Set(path);next.add(q.id);
      const parents=(q.parentIds||q.dependsOn||[]).filter(id=>byId.has(id)&&!next.has(id));
      const level=parents.length?1+Math.max(...parents.map(id=>depth(byId.get(id),next))):0;
      levels.set(q.id,level);return level;
    }
    rows.forEach(q=>depth(q));
    const groups=[];
    rows.forEach(q=>{const level=levels.get(q.id);(groups[level]||(groups[level]=[])).push(q);});
    return groups.filter(Boolean).map(group=>group.sort((a,b)=>(a.position||0)-(b.position||0)));
  }
  const views=new Map();
  function viewValue(key,fallback){return views.has(key)?views.get(key):fallback;}
  function writeView(key,value){views.set(key,value);return value;}
  function relationView(relations=[],mode='issues'){
    const issues=relations.filter(e=>e.issueCandidate),observed=relations.filter(e=>!e.issueCandidate&&e.now>0),historical=relations.filter(e=>e.now===0);
    return {issues,observed,historical,edges:mode==='observed'?relations.filter(e=>e.now>0):issues};
  }
  root.MonitorIntegrationModel={matchesRun,scopeKey,questionRows,questionLevels,viewValue,writeView,relationView};
})(typeof window==='undefined'?globalThis:window);
