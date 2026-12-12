import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync,readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {Cadical,createModule} from '../docs/vendor/cadical/index.js';
const require=createRequire(import.meta.url);
const {loadPyodide}=require('../docs/runtime/pyodide.js');
function brute(rows){
 const n=rows.length,m=rows[0].length,k=n*m,givens=rows.join('');
 let count=0;
 for(let mask=0;mask<2**k;mask++){
  const s=Array.from({length:k},(_,i)=>mask>>i&1?'B':'W');
  if(s.some((v,i)=>givens[i]!=='.'&&v!==givens[i]))continue;
  let valid=true;
  for(let r=0;r<n-1;r++)for(let c=0;c<m-1;c++){
   const i=r*m+c;if(s[i]===s[i+1]&&s[i]===s[i+m]&&s[i]===s[i+m+1])valid=false;
  }
  if(!valid)continue;
  for(const col of 'BW'){
   const a=s.indexOf(col);if(a<0){valid=false;break;}
   const seen=new Set([a]),q=[a];
   for(const i of q){
    let r=Math.floor(i/m),c=i%m;
    for(const [x,y] of [[r-1,c],[r+1,c],[r,c-1],[r,c+1]]){
     const j=x*m+y;
     if(x>=0&&x<n&&y>=0&&y<m&&s[j]===col&&!seen.has(j)){seen.add(j);q.push(j);}
    }
   }
   if(seen.size!==s.filter(v=>v===col).length)valid=false;
  }
  if(valid)count++;
 }
 return count;
}

test('vendored Pyodide and CaDiCaL solve independently generated boards',async()=>{
 const runtime=fileURLToPath(new URL('../docs/runtime/',import.meta.url));
 const py=await loadPyodide({indexURL:runtime});
 const mod=await createModule(),active=[];
 globalThis.yinyangCreateSAT=()=>{
  const sat=new Cadical(mod);active.push(sat);
  return {
   add(csv){sat.addClause(csv===''?[]:csv.split(',').map(Number));},
   check(ms,n){const end=performance.now()+ms;sat.setTerminate(()=>performance.now()>=end);
    const code=sat.solve();if(code==='unsatisfiable')return 'unsat';if(code!=='satisfiable')return 'unknown';
    return Array.from({length:n},(_,i)=>sat.value(i+1)?'B':'W').join('');
   }
  };
 };
 const engine=new URL('../docs/engine/',import.meta.url);
 py.FS.mkdir('/engine');
 for(const name of readdirSync(engine))if(/\.(py|json)$/.test(name))
  py.FS.writeFile('/engine/'+name,readFileSync(new URL(name,engine)));
 py.runPython("import sys;sys.path.insert(0,'/engine');from web_entry import solve_gate_json");
 const solve=py.globals.get('solve_gate_json');
 // Synthetic fixtures: no input data sourced from a public puzzle database.
 const cases=[
  ['BB','B.'],
  ['..','..'],
  ['BB','BB'],
  ['B..','...','..W'],
  ['BB.','W..','..W'],
  ['BW..','....','.W..','..BB'],
  ['BWW.','B..W','B...','BBBB']
 ];
 try{
  for(const rows of cases){
   const count=brute(rows);
   const request={rows,mode:'solve',goal:'unique',trial:'look',level:7,timeout:10,limit:2,verify:false};
   const a=JSON.parse(solve(JSON.stringify(request)));
   assert.equal(a.summary.status,count===0?'unsat':count===1?'unique':'multiple',rows.join('/'));
   for(const s of a.solutions){
    assert.equal(brute(s),1);
    assert.ok(rows.every((r,i)=>[...r].every((v,j)=>v==='.'||s[i][j]===v)));
   }
   for(const sat of active.splice(0))sat.dispose();
  }
  // A score run and a bundled original example; independent unique-check path.
  const rows=readFileSync(new URL('../docs/examples/joseki19.txt',import.meta.url),'utf8').trim().split(/\r?\n/).slice(1);
  const a=JSON.parse(solve(JSON.stringify({rows,mode:'score',goal:'unique',trial:'look',level:7,timeout:30,limit:2,verify:false})));
  assert.equal(a.summary.status,'unique');
  assert.equal(a.summary.difficulty.score,5.1);
 }finally{
  for(const sat of active)sat.dispose();solve.destroy();delete globalThis.yinyangCreateSAT;
 }
});
