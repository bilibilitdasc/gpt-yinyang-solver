import {test} from 'node:test';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {buildReplay,patternLabel,replayViewFor,trialProof,buildBranchReplay,buildMainReplay} from '../docs/replay.mjs';

test('relations occupy a step without colouring a cell; grouped moves rewind',()=>{
  const replay=buildReplay(['B.','..'],[
    {application:1,tier:5,kind:'pair',cells:[1,2],different:1,window:[1,1,2,2]},
    {application:2,tier:8,kind:'cell',row:1,col:2,colour:0,trial_cell:[2,1]},
    {application:2,tier:8,kind:'cell',row:2,col:1,colour:1,trial_cell:[2,1]},
  ]);
  assert.equal(replay.steps.length,2);
  assert.equal(replay.coloursAt(0).join(''),'B...');
  assert.equal(replay.coloursAt(1).join(''),'B...');
  assert.deepEqual([...replay.steps[0].related],[1,2]);
  assert.deepEqual([...replay.steps[0].context],[0,1,2,3]);
  assert.equal(replay.coloursAt(2).join(''),'BWB.');
  assert.equal(replay.steps[1].remaining,1);
  assert.equal(replay.coloursAt(0).join(''),'B...');
});

const py=String.raw`
import sys,json
from pathlib import Path
sys.path.insert(0,'docs/engine')
from web_entry import solve_json
with open(sys.argv[1]) as p:
    rows=p.read().splitlines()[1:]
req=dict(rows=rows,mode=sys.argv[3],goal='one',trial=sys.argv[2],level=7,timeout=30,limit=0,verify=False)
print(json.dumps(dict(rows=rows, answer=json.loads(solve_json(json.dumps(req))))))
`;
const example='docs/examples/joseki19.txt';
function run(path,trial,mode='score'){
  return JSON.parse(execFileSync('python',['-c',py,path,trial,mode]));
}
function verify({rows,answer}){
  const rr=buildReplay(rows,answer.steps);
  assert.equal(rr.coloursAt(0).join(''),rows.join(''));
  assert.equal(rr.coloursAt(rr.steps.length).join(''),answer.derived.join(''));
  for(const [i,s] of rr.steps.entries())assert.equal(s.application,i+1);
  return rr;
}

test('the official 80-clue example replays every recorded move, including windows',()=>{
  const r=run(example,'look'),rr=verify(r);
  assert.equal(r.answer.summary.difficulty.score,5.1);
  assert.ok(rr.steps.some(s=>s.entries.some(e=>e.window?.length===4)));
  assert.equal(rr.steps.at(-1).remaining,0);
});
test('fast mode has no trace, even when it finds a solution',()=>{
  const r=run(example,'dfs','solve');
  assert.equal(r.answer.solutions.length,1);
  assert.deepEqual(r.answer.steps,[]);
});

test('template labels report the number of stones, not the tier',()=>{
  assert.equal(patternLabel({rule:'catalogue_pattern',clue_count:4,tier:3}),'四子定式');
  assert.equal(patternLabel({rule:'catalogue_pattern',clue_count:5,tier:3}),'五子定式');
  assert.equal(patternLabel({rule:'catalogue_pattern',clue_count:6,tier:4}),'六子定式');
  assert.equal(patternLabel({rule:'exit_connectivity_pattern',premises:Array(7),tier:6}),'七子出口定式');
});
test('premises mark only already present stones, not outputs or empty context',()=>{
  const rr=buildReplay(['B.W','...'],[
    {application:1,tier:1,kind:'cell',row:2,col:2,colour:1,block:[0,1,3,4],known_premises:[0]},
    {application:2,tier:3,kind:'cell',row:1,col:2,colour:0,premises:[[1,1,1],[2,2,1],[2,3,0]]},
    {application:2,tier:3,kind:'cell',row:2,col:3,colour:0,known_premises:[1,2]},
  ]);
  assert.deepEqual([...rr.steps[0].premises],[0]);
  assert.deepEqual([...rr.steps[1].premises],[0,4,2]);
  assert.deepEqual([...rr.steps[1].changes],[1,5]);
});

test('only the unique solution view, or a separate logical state, owns replay',()=>{
  assert.equal(replayViewFor('unique',5),'0');
  assert.equal(replayViewFor('multiple',5),'derived');
  assert.equal(replayViewFor('unknown',5),'derived');
  assert.equal(replayViewFor('multiple',0),null);
});

test('hypothetical replay starts before the main step and detects use of prior provisional stones',()=>{
  const before=['B.','..'];
  const branch={assumption:1,steps:[
    {kind:'cell',tier:1,rule:'basic_2x2',row:2,col:1,colour:0,known_premises:[0,1]},
    {kind:'cell',tier:1,rule:'basic_2x2',row:2,col:2,colour:1,known_premises:[0,2]},
  ]};
  const p=buildBranchReplay(before,[1,2],branch);
  assert.equal(p.at(0).colours.join(''),'BB..');
  assert.equal(p.pivot,1);
  assert.deepEqual([...p.at(1).dependencies],[0,1]);
  assert.equal(p.at(2).colours.join(''),'BBWB');
  assert.deepEqual([...p.at(2).dependencies],[0,2]);
  assert.equal(p.assignedAt[2],1);
  assert.deepEqual(before,['B.','..']);
});


test('synthetic refutation and common-conclusion traces replay separately',()=>{
  const before=['B.','..'];
  const forced={assumption:1,contradiction:false,steps:[
    {kind:'cell',tier:1,rule:'basic_2x2',row:2,col:1,colour:0,known_premises:[0,1]}
  ]};
  const rejected={assumption:0,contradiction:true,steps:[],detail:{code:'disconnected'}};
  const trial={id:1,cell:[1,2],branches:[forced,rejected]};
  const ref=trialProof(trial);
  assert.deepEqual(ref.phases.map(s=>[s.kind,s.branch.assumption]),
    [['hypothesis',0],['therefore',1],['deduction',1]]);
  const common=trialProof({...trial,branches:[forced,{...rejected,contradiction:false}]});
  assert.equal(common.kind,'common');
  assert.deepEqual(common.phases.map(s=>s.branch.assumption),[1,0]);
  const steps=[
    {application:1,rule:'trial_contradiction',kind:'cell',tier:8,row:1,col:2,colour:1,trial_id:1},
    {...forced.steps[0],application:1,trial_id:1}
  ];
  const main=buildMainReplay(before,steps,new Map([[1,trial]]));
  assert.equal(main.steps.length,2);
  assert.equal(main.coloursAt(0).join(''),'B...');
  assert.equal(main.coloursAt(1).join(''),'BB..');
  assert.equal(main.coloursAt(2).join(''),'BBW.');
  assert.equal(main.steps[1].entries[0].replay_phase,'follow');
  assert.equal(main.steps[1].level,1);
});
