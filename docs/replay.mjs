// A replay is a projection of the solver's unconditional trace, not of a solution
// witness: recursive search and SAT never appear as deductions.
export function buildReplay(rows, trace) {
  const width=rows[0].length, initial=rows.join(''), size=initial.length;
  const inside=i=>Number.isInteger(i)&&i>=0&&i<size;
  const index=(r,c)=>r>=1&&r<=rows.length&&c>=1&&c<=width?(r-1)*width+c-1:-1;
  const assignedAt=new Uint32Array(size), assigned=initial.split('');
  const steps=[];
  let step, remaining=assigned.filter(v=>v==='.').length;
  for(const e of trace){
    if(step?.application!==e.application){
      step={application:e.application,level:e.tier,entries:[],changes:new Set(),related:new Set(),context:new Set(),premises:new Set(),remaining};
      steps.push(step);
    }
    if(e.kind==='cell'){
      const i=index(e.row,e.col);
      if(inside(i)&&assigned[i]==='.'&&(e.colour===0||e.colour===1)){
        assigned[i]='WB'[e.colour];assignedAt[i]=steps.length;
        step.changes.add(i);remaining--;
      }
    }else if(e.cells?.length===2){
      for(const i of e.cells)if(inside(i))step.related.add(i);
    }
    const addPremise=i=>{
      if(inside(i)&&assigned[i]!=='.'&&assignedAt[i]<steps.length)step.premises.add(i);
    };
    for(const i of e.block||[]){
      if(inside(i))step.context.add(i);
      if(!e.known_premises)addPremise(i);
    }
    for(const i of [...(e.known_premises||[]),...(e.component||[]),
      e.inside_same_colour,e.outside_same_colour,e.anchor])addPremise(i);
    for(const [r,c] of e.premises||[])addPremise(index(r,c));
    if(e.trial_cell){const i=index(...e.trial_cell);if(inside(i))step.context.add(i);}
    if(e.window){
      const [r,c,h,w]=e.window;
      for(let a=r;a<r+h;a++)for(let b=c;b<c+w;b++){
        const i=index(a,b);
        if(inside(i)){step.context.add(i);addPremise(i);}
      }
    }
    step.entries.push(e);
    step.remaining=remaining;
  }
  return {steps,initial,assigned,assignedAt,coloursAt(n){
    return assigned.map((v,i)=>assignedAt[i]<=n?v:initial[i]);
  }};
}

// Count the actual clue stones in the template, not the tier or exit count.
export function patternLabel(event){
  const count=event.rule==='catalogue_pattern'?event.clue_count
    :event.rule==='exit_connectivity_pattern'?event.premises?.length:0;
  if(!Number.isInteger(count)||count<=0)return '';
  const n=['','一','二','三','四','五','六','七','八','九','十'][count]||String(count);
  return n+'子'+(event.rule==='exit_connectivity_pattern'?'出口定式':'定式');
}

// Do not play deduction events over an editable input or a search witness.
export function replayViewFor(status,steps){
  if(!steps||!status)return null;
  return status==='unique'?'0':'derived';
}

// The proof structure follows logic, not the order in which the solver probed.
export function trialProof(trial){
  const black=trial.branches.find(b=>b.assumption===1);
  const white=trial.branches.find(b=>b.assumption===0);
  if(!black||!white)return null;
  if(!!black.contradiction!==!!white.contradiction){
    const [failed,forced]=black.contradiction?[black,white]:[white,black];
    return {kind:'refutation',phases:[
      {kind:'hypothesis',branch:failed},
      {kind:'therefore',branch:forced},
      {kind:'deduction',branch:forced},
    ]};
  }
  if(black.contradiction)return {kind:'impossible',phases:[black,white].map(branch=>({kind:'hypothesis',branch}))};
  return {kind:'common',phases:[black,white].map(branch=>({kind:'hypothesis',branch}))};
}

// A branch starts at the frame BEFORE the main deduction. The pivot is seeded
// independently so it remains distinguishable from everything inferred from it.
export function buildBranchReplay(before,pivot,branch){
  const width=before[0].length;
  const index=(pivot[0]-1)*width+pivot[1]-1;
  const rows=before.slice(),r=pivot[0]-1,c=pivot[1]-1;
  rows[r]=rows[r].slice(0,c)+'WB'[branch.assumption]+rows[r].slice(c+1);
  const stream=buildReplay(rows,branch.steps.map((entry,i)=>({...entry,application:i+1})));
  return {...stream,pivot:index,at(n){
    const step=stream.steps[n-1], active=step?.premises||new Set();
    const knots=step?.entries[0]?.relation_path||[];
    return {colours:stream.coloursAt(n),dependencies:active,relations:step?.related||new Set(),
      previousRelations:new Set(knots.flatMap(e=>e.slice(0,2)))};
  }};
}

const factKey=e=>e.kind==='cell'?['c',e.row,e.col,e.colour].join(':')
  :e.cells?.length===2?['r',Math.min(...e.cells),Math.max(...e.cells),e.different].join(':'):null;

// After a refutation the other colour is forced. Promote its recorded
// deductions to main-board frames, without counting another scored rule.
export function buildMainReplay(rows,trace,trials){
  const entries=[], groups=[], known=new Set();
  let serial=0;
  for(const e of trace){
    if(groups.at(-1)?.source!==e.application)groups.push({source:e.application,items:[]});
    groups.at(-1).items.push(e);
  }
  function place(items, source, phase){
    if(!items.length)return;
    ++serial;
    for(const e of items){
      entries.push({...e,application:serial,replay_source:source,replay_phase:phase});
      const key=factKey(e);if(key)known.add(key);
    }
  }
  for(const {source,items} of groups){
    const first=items[0], trial=trials.get(first.trial_id), proof=trial&&trialProof(trial);
    if(first.rule!=='trial_contradiction'||proof?.kind!=='refutation'){
      place(items,source,null);continue;
    }
    const [r,c]=trial.cell, accepted=proof.phases.find(s=>s.kind==='deduction').branch;
    const pivot=items.find(e=>e.kind==='cell'&&e.row===r&&e.col===c&&e.colour===accepted.assumption);
    if(!pivot){place(items,source,null);continue;}
    place([pivot],source,'forced');
    for(const e of accepted.steps){
      const key=factKey(e);
      if(key&&!known.has(key))place([{...e,trial_id:null}],source,'follow');
    }
    // Merging a fork can expose a relation not emitted verbatim in its trace.
    const leftovers=items.filter(e=>e!==pivot&&!known.has(factKey(e)));
    if(leftovers.length)place(leftovers.map(e=>({...e,rule:'refutation_merge',trial_id:null})),source,'follow');
  }
  return buildReplay(rows,entries);
}
