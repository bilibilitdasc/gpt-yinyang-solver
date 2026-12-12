let engine, prepareSAT;
const activeSolvers = new Set();
const files = ['yinyang.py','graded_solver.py','legacy_graded_solver.py','solve_yinyang.py',
  'solver.py','contradiction.py','catalogue_table.py','patterns.json','exit_patterns.json','web_entry.py',
  'board.py','gate_engine.py','prelude.py','browser_cnf.py'];
async function boot() {
  const runtime = new URL('./runtime/', self.location.href).href;
  importScripts(new URL('pyodide.js',runtime).href);
  const filesPromise = Promise.all(files.map(async name=>{
    const response = await fetch(new URL('./engine/'+name,self.location.href));
    if (!response.ok) throw new Error('无法加载求解文件：'+name);
    return [name,new Uint8Array(await response.arrayBuffer())];
  }));
  const [py, content] = await Promise.all([loadPyodide({indexURL:runtime}), filesPromise]);
  py.FS.mkdir('/engine');
  for(const [name,bytes] of content) py.FS.writeFile('/engine/'+name,bytes);
  py.runPython("import sys\nsys.path.insert(0, '/engine')\nfrom web_entry import solve_json, solve_gate_json");
  return {v4:py.globals.get('solve_json'), gate:py.globals.get('solve_gate_json')};
}
async function bootSAT() {
  const {Cadical,createModule}=await import('./vendor/cadical/index.js');
  const mod=await createModule();
  self.yinyangCreateSAT=()=>{
    const sat=new Cadical(mod);
    activeSolvers.add(sat);
    return {
      add(csv){sat.addClause(csv===''?[]:csv.split(',').map(Number));},
      check(ms,n){
        const end=performance.now()+ms;
        sat.setTerminate(()=>performance.now()>=end);
        const code=sat.solve();
        if(code==='unsatisfiable')return 'unsat';
        if(code!=='satisfiable')return 'unknown';
        let bits='';
        for(let i=1;i<=n;i++)bits+=sat.value(i)?'B':'W';
        return bits;
      }
    };
  };
}
self.onmessage = async ({data:{id,request}}) => {
  try {
    if (!engine || request.use_gate&&!prepareSAT) {
      self.postMessage({id,type:'loading'});
      const ready = engine || boot();
      if(request.use_gate&&!prepareSAT)prepareSAT=bootSAT();
      [engine] = await Promise.all([ready,request.use_gate?prepareSAT:null]);
    }
    self.postMessage({id,type:'running'});
    const answer = JSON.parse(engine[request.use_gate?'gate':'v4'](JSON.stringify(request)));
    self.postMessage({id,type:'result',answer});
  } catch(err) {
    self.postMessage({id,type:'error',message:String(err.message || err).slice(-500)});
  } finally {
    for(const sat of activeSolvers)sat.dispose();
    activeSolvers.clear();
  }
};
