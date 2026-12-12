import {parseBoard,boardText} from './board.mjs';
import {buildMainReplay,patternLabel,replayViewFor,trialProof,buildBranchReplay} from './replay.mjs';

const $=id=>document.getElementById(id);
const storeKey='matrix.yinyang.input.v1';
const colour={'.':'空',B:'黑',W:'白'};
const blank=(n,m)=>Array.from({length:n},()=>'.'.repeat(m));
let rows=blank(9,9), history=[], cells=[], brush='cycle', focus=0;
let result=null, worker=null, active=0, serial=0, loadingGuard=null, differenceIndices=new Set();
let replay=null, replayNumber=0, replayActive=false, trials=new Map(), visibleTrial=null;
try{const past=localStorage.getItem(storeKey);if(past)rows=parseBoard(past);}catch{}
const status=(message,description='',kind='')=>{
  $('status').textContent=message;$('status').dataset.kind=kind;$('detail').textContent=description;
};
function setBusy(b){
  $('solve').disabled=b;$('cancel').hidden=!b;$('progress').hidden=!b;
  $('board').setAttribute('aria-busy',String(b));
  $('solveForm').setAttribute('aria-busy',String(b));
}
function clearGuard(){clearTimeout(loadingGuard);loadingGuard=null;}
function stopWorker(){
  if(worker){worker.terminate();worker=null;}
  clearGuard();active=0;setBusy(false);
}
function resetResult(m='尚未运行',d=''){
  if(active)stopWorker();
  result=null;differenceIndices.clear();
  $('facts').replaceChildren();$('facts').hidden=true;
  $('resultActions').hidden=true;$('openReplay').hidden=true;$('proofHint').hidden=true;
  replay=null;replayNumber=0;replayActive=false;$('replay').hidden=true;
  trials.clear();renderTrial(null);
  $('replayFacts').hidden=true;$('replayFacts').open=false;$('replayItems').replaceChildren();
  status(m,d||'录入完成后即可运行。');
}
function pushHistory(){
  history.push(rows.slice());if(history.length>80)history.shift();
}
function save(){try{localStorage.setItem(storeKey,boardText(rows));}catch{}}
function swapBoard(next,show,remember=true){
  if(remember)pushHistory();
  rows=next.slice();focus=0;
  resetResult(show,'已就绪。点「开始运行」求解或评分。');
  render();save();
}
function meta(){
  const bits=rows.join('');
  $('boardMeta').textContent=rows.length+' × '+rows[0].length+' · '+[...bits].filter(x=>x!=='.').length+' 个给定';
  $('undo').disabled=!history.length;
}
function showing(){
  if(replayActive){
    const flat=replay.coloursAt(replayNumber),m=rows[0].length;
    return rows.map((_,r)=>flat.slice(r*m,(r+1)*m).join(''));
  }
  if(!result||$('view').value==='initial')return rows;
  if($('view').value==='derived')return result.derived;
  return result.solutions[Number($('view').value)]||rows;
}
function updateCell(i,v,given,readOnly){
  const b=cells[i],m=rows[0].length;
  b.dataset.z=v;b.classList.toggle('difference',readOnly&&differenceIndices.has(i));b.classList.toggle('deduced',v!=='.'&&given==='.');b.setAttribute('aria-readonly',String(readOnly));
  b.setAttribute('aria-label',`第 ${Math.floor(i/m)+1} 行第 ${i%m+1} 列，${colour[v]}${v!=='.'?(given!=='.'?'，给定':'，推得'):''}`);
}
function render(){
  const n=rows.length,m=rows[0].length,b=$('board');b.replaceChildren();cells=[];
  b.style.setProperty('--cols',m);b.style.setProperty('--zoom-width',(m*31+18)+'px');
  b.setAttribute('aria-rowcount',n);b.setAttribute('aria-colcount',m);
  for(let r=0;r<n;r++){
    const row=document.createElement('div');row.className='boardrow';row.setAttribute('role','row');
    for(let c=0;c<m;c++){
      const id=r*m+c,el=document.createElement('button');el.type='button';el.className='cell';el.dataset.index=id;
      el.setAttribute('role','gridcell');el.tabIndex=id===focus?0:-1;
      if(c===0)el.classList.add('firstcol');if(c===m-1)el.classList.add('lastcol');
      if(r===0)el.classList.add('firstrow');if(r===n-1)el.classList.add('lastrow');
      if(n===19&&m===19&&[3,9,15].includes(r)&&[3,9,15].includes(c))el.classList.add('star');
      el.append(document.createElement('span'));row.append(el);cells.push(el);
    }
    b.append(row);
  }
  renderView();meta();
}
function renderView(){
  const entryView=replayViewFor(result?.summary?.status,replay?.steps.length);
  $('openReplay').hidden=!entryView||$('view').value!==entryView;
  if(entryView)$('proofHint').hidden=$('openReplay').hidden;
  const shown=showing(),readOnly=shown!==rows,m=rows[0].length;
  const step=replayActive?replay.steps[replayNumber-1]:null;
  $('board').classList.toggle('replaying',replayActive);
  cells.forEach((cell,i)=>{
    updateCell(i,shown[Math.floor(i/m)][i%m],rows[Math.floor(i/m)][i%m],readOnly);
    if(replayActive)cell.classList.remove('difference');
    const premise=!!step?.premises.has(i);
    cell.classList.toggle('replay-premise',premise);
    if(premise)cell.setAttribute('aria-label',cell.getAttribute('aria-label')+'，本步用到的前提');
    cell.classList.toggle('replay-context',!!step?.context.has(i));
    cell.classList.toggle('replay-related',!!step?.related.has(i));
    const newStone=!!step?.changes.has(i);
    cell.classList.toggle('replay-new',newStone);
    if(newStone)cell.setAttribute('aria-label',cell.getAttribute('aria-label')+'，本步新推出');
  });
  $('boardHelp').textContent=replayActive?'回放为只读。要修改给定，请退出回放并切回「原始盘面」。'
    :readOnly?(differenceIndices.size?'金边标出两张解不同的格。带小点的是推得的棋子。':'带小点的是推得的棋子。要修改给定，请切回「原始盘面」。'):'点格循环：空 → 黑 → 白。也可以先选黑、白或擦除。';
  $('exportResult').disabled=!readOnly;
  $('exportResult').textContent=replayActive?'导出本步盘面':$('view').value==='derived'?'导出推导盘面':'导出当前解';
}
function chooseFocus(i,activate){
  if(!cells[i])return;
  if(cells[focus])cells[focus].tabIndex=-1;focus=i;cells[i].tabIndex=0;
  if(activate)cells[i].focus();
}
function edit(i,selected=brush,backwards=false){
  if(showing()!==rows)return;
  const m=rows[0].length,r=Math.floor(i/m),c=i%m,old=rows[r][c];
  const choices='.BW';
  const next=selected==='cycle'?choices[(choices.indexOf(old)+(backwards?2:1))%3]:selected;
  if(old===next)return;
  pushHistory();rows[r]=rows[r].slice(0,c)+next+rows[r].slice(c+1);
  resetResult('盘面已修改','可重新运行求解。');updateCell(i,next,next,false);meta();save();
}
function undo(){
  if(history.length)swapBoard(history.pop(),'已撤销',false);
}
$('undo').onclick=undo;
$('board').addEventListener('click',e=>{const el=e.target.closest('.cell');if(el){const i=Number(el.dataset.index);chooseFocus(i,true);edit(i);}});
$('board').addEventListener('contextmenu',e=>{const el=e.target.closest('.cell');if(el){e.preventDefault();const i=Number(el.dataset.index);chooseFocus(i,true);edit(i,'cycle',true);}});
$('board').addEventListener('keydown',e=>{
  const el=e.target.closest('.cell');if(!el)return;
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='z'){e.preventDefault();undo();return;}
  if(e.ctrlKey||e.metaKey||e.altKey)return;
  const i=Number(el.dataset.index),m=rows[0].length,r=Math.floor(i/m),c=i%m;
  let j=i;
  if(e.key==='ArrowLeft'&&c>0)j--;else if(e.key==='ArrowRight'&&c<m-1)j++;
  else if(e.key==='ArrowUp'&&r>0)j-=m;else if(e.key==='ArrowDown'&&r<rows.length-1)j+=m;
  else if(e.key==='Home')j=r*m;else if(e.key==='End')j=r*m+m-1;
  if(j!==i){e.preventDefault();chooseFocus(j,true);return;}
  const z={b:'B',w:'W','1':'B','2':'W','0':'.','.':'.',backspace:'.',delete:'.'}[e.key.toLowerCase()];
  if(z){e.preventDefault();edit(i,z);}
});
document.querySelectorAll('[data-brush]').forEach(el=>el.onclick=()=>{
  brush=el.dataset.brush;
  document.querySelectorAll('[data-brush]').forEach(b=>b.setAttribute('aria-pressed',String(b===el)));
  if(result&&showing()!==rows){$('view').value='initial';leaveReplay();}
});
$('zoom').onclick=()=>{
  const zoomed=$('board').classList.toggle('zoomed');$('zoom').setAttribute('aria-pressed',String(zoomed));$('zoom').textContent=zoomed?'适配':'放大';
};
$('newOpen').onclick=()=>{
  $('rows').value=rows.length;$('cols').value=rows[0].length;$('newDialog').showModal();
};
$('newForm').onsubmit=e=>{
  e.preventDefault();swapBoard(blank(Number($('rows').value),Number($('cols').value)),'空盘已创建');$('newDialog').close();
};
$('importOpen').onclick=()=>{
  $('importError').textContent='';$('raw').value='';$('file').value='';$('importDialog').showModal();$('raw').focus();
};
document.querySelectorAll('dialog [value=close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
$('file').onchange=async()=>{
  const f=$('file').files[0];if(!f)return;
  $('importError').textContent='';
  try{
    if(f.size>100000)throw new Error('文件太大，请选择小于 100 KB 的盘面文件。');
    $('raw').value=await f.text();
  }catch(e){$('importError').textContent=e.message;}
};
$('importForm').onsubmit=e=>{
  e.preventDefault();
  try{swapBoard(parseBoard($('raw').value),'盘面已导入');$('importDialog').close();}
  catch(e){$('importError').textContent=e instanceof SyntaxError?'JSON 格式无效。':e.message;}
};
$('example').onclick=async()=>{
  $('example').disabled=true;
  try{
    const r=await fetch('./examples/joseki19.txt');
    if(!r.ok)throw new Error('例题加载失败，请重试。');
    swapBoard(parseBoard(await r.text()),'已载入《定式之间 II》80 子重制版');
  }catch(e){status('例题加载失败',e.message,'error');}
  finally{$('example').disabled=false;}
};
function download(board,name){
  const url=URL.createObjectURL(new Blob([boardText(board)],{type:'text/plain;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1500);
}
$('exportBoard').onclick=()=>download(rows,'yinyang-puzzle.txt');
$('exportResult').onclick=()=>{if(result&&showing()!==rows)download(showing(),'yinyang-result.txt');};
$('view').onchange=()=>leaveReplay();

function useGate(){return $('goal').value==='unique'&&$('uniqueEngine').value==='gate';}
const shallowModes=new Set(['look','common']);
const isRecursive=t=>t==='dfs'||t==='hybrid';
function settings(){
  const score=$('mode').value==='score',gate=useGate(),goal=$('goal').value;
  let trial=$('trial').value;
  $('limitLabel').hidden=goal!=='enum';$('limit').disabled=goal!=='enum';
  $('uniqueEngineLabel').hidden=goal!=='unique';
  for(const o of $('trial').options)o.disabled=gate&&isRecursive(o.value);
  if(gate&&isRecursive(trial))trial=$('trial').value=trial==='hybrid'?'look':'none';
  $('trialLabel').hidden=gate&&!score;
  $('verificationLabel').hidden=gate||!(score&&!isRecursive(trial)&&goal!=='one');
  $('probeLevel').disabled=$('probeSteps').disabled=!(shallowModes.has(trial)||trial==='hybrid')||(gate&&!score);
  $('configHint').textContent=gate
    ? '基础推理最多 600 毫秒，卡住交给 SAT。'+(score?' 验证唯一后，从原题按所选策略评分。':'')
    : score
    ? trial==='none'?'按第 1～7 级评分。卡住时保留推导进度。'
      : isRecursive(trial)?'仅在实际使用递归搜索后，难度才标未知。':'单层试探计第 8 级，不在试探支内再开分支。'
    : trial==='none'?'仅做确定性推理，不使用回溯。':'以求解为目标，不显示难度分。';
}
$('mode').onchange=()=>{
  $('trial').value=$('mode').value==='solve'?'dfs':'look';settings();
};
$('goal').onchange=settings;$('trial').onchange=settings;$('uniqueEngine').onchange=settings;

const names={unsat:'无解',unique:'已证明唯一解',multiple:'至少有两个解',found_one:'找到一个解',uniqueness_unknown:'找到一解，唯一性未定',unknown:'未能判定'};
const stops={logic_stalled:'当前推理策略已无进展',time:'达到时间预算',nodes:'达到搜索预算',solution_limit:'达到枚举上限'};
const rules={basic_2x2:'2×2 局部推理',known_component_single_exit:'单出口',colour_articulation:'连通必经格',colour_unreachable:'颜色不可达',boundary_same_colour_arc:'同色边界段',boundary_segment_connection:'边界段连通',boundary_projection:'边界投影',boundary_rim_feedback:'边界向内推理',catalogue_pattern:'定式',exit_connectivity_pattern:'出口连通性定式',colour_relation_closure:'同异色传递',trial_common:'双支共同结论',trial_contradiction:'单支矛盾',relation_2x2:'2×2 同异色关系',rectangle_balance:'矩形界面平衡'};
Object.assign(rules,{direct_edge_colour:'由相邻关系填色',local_window_enumeration:'局部枚举',
  relation_window:'含同异色约束的局部枚举',boundary_domain_relation:'边界同异色关系',boundary_relation_rim:'边界关系反馈',
  no_premature_interface_loop:'分界线不能提前闭合',transitive_adjacent_relation:'相邻关系传递',
  refutation_merge:'归并已确定的关系',interface_rectangle_balance:'矩形界面平衡',boundary_interface_loop:'边界分界线',interface_single_exit:'分界线单出口'});
const ruleLabel=rule=>rules[rule]||rule;
const eventLabel=e=>patternLabel(e)||ruleLabel(e.rule);
const coord=(r,c)=>'R'+r+'C'+c;
const coordIndex=i=>coord(Math.floor(i/rows[0].length)+1,i%rows[0].length+1);
function stepReason(e){
  const window=e.window;
  if(window){
    const [r,c,h,w]=window;
    return h+'×'+w+' 窗口 '+coord(r,c)+' 至 '+coord(r+h-1,c+w-1)
      +(Number.isInteger(e.local_models)?'，'+e.local_models+' 种允许填法均推出这些结论':'');
  }
  if(e.trial_cell){
    const pivot=coord(...e.trial_cell);
    return e.rule==='trial_contradiction'?pivot+' 假设为'+colour['WB'[e.impossible_colour]]+'时出现矛盾，因此该格必为'+colour['WB'[1-e.impossible_colour]]
      :'分别假设 '+pivot+' 为黑、为白，只保留两支共同推出的结论';
  }
  if(e.pattern!==undefined)return '编号 #'+e.pattern;
  if(e.exit_pattern)return '编号 '+e.exit_pattern;
  if(e.block?.length)return e.block.length===4?'涉及 '+coordIndex(e.block[0])+' 左上起的 2×2':'涉及 '+e.block.map(coordIndex).join('、');
  if(e.rule==='colour_articulation')return '同色棋子要连通，必须经过这些格';
  if(e.rule==='colour_unreachable')return '这些格无法接入一种颜色的连通块，只能填另一种颜色';
  if(e.rule==='known_component_single_exit')return '同色棋群要接到外部，只能从这些出口延伸';
  return '';
}
const factLabel=e=>e.kind==='cell'?coord(e.row,e.col)+' 为'+colour['WB'[e.colour]]
  :e.cells?.length===2?e.cells.map(coordIndex).join(' 与 ')+(e.different?' 异色':' 同色'):eventLabel(e);
function contradictionText(b){
  const f=b.detail;
  const pts=f?.cells?.map(coordIndex)||[];
  const c=colour['WB'[f?.colour]];
  if(f?.code==='disconnected')
    return pts.join(' 与 ')+' 都是'+c+'子，但把所有空格都当成可走，也无法绕过'+colour['WB'[1-f.colour]]+'子把它们连起来，违反'+c+'子必须连成一片的规则。';
  if(f?.code==='disconnected_abstract')return c+'子的可连通区域被已有棋子或异色关系隔开。';
  if(f?.code==='invalid_2x2')return pts[0]+' 左上起的 2×2 '+(f.form==='monochrome'?'变成四子同色':'变成黑白棋盘格，导致黑白不能各自连通')+'。';
  if(f?.code==='no_local'){
    const place=f.window?coord(f.window[0],f.window[1])+' 左上起的 '+f.window[2]+'×'+f.window[3]
      :pts[0]?pts[0]+' 左上起的局部区域':'该局部';
    return place+'没有符合已有棋子和约束的填法。';
  }
  if(f?.code==='cell_conflict')return pts[0]+' 已是'+colour['WB'[f.previous]]+'，但「'+ruleLabel(f.rule)+'」又要求它为'+c+'。';
  if(f?.code==='relation_conflict')return pts.join(' 与 ')+' 必须'+(f.different?'异色':'同色')+'，却与先前推得的同异色关系相冲突。';
  const plain={'no legal boundary':'边界没有合规的黑白排列。',
    'no colour-only boundary model':'边界没有符合已知颜色和邻近格限制的排列。',
    'no local completion':'有个局部已经没有合法填法。',
    'boundary segment conflicts with known cell':'边界连通迫使某格取与已知棋子相反的颜色。',
    'possible interface disconnected':'黑白两色之间的分界线无法连起来。',
    'missing colour':'填满后只剩一种颜色，不符合两种颜色都要出现的规则。'};
  return plain[b.contradiction]||'违反已有约束（引擎记录：'+b.contradiction+'）。';
}
function renderTrial(trial){
  const d=$('replayTrial'), list=$('replayBranches');
  d.hidden=!trial;
  if(visibleTrial===trial)return;
  visibleTrial=trial;d.open=false;list.replaceChildren();
  if(!trial)return;
  $('replayTrialTitle').textContent=trial.branches.some(b=>b.contradiction)?'展开反证过程':'展开假设与共同结论';
}
function branchBefore(){
  const flat=replay.coloursAt(replayNumber-1),m=rows[0].length;
  return rows.map((_,i)=>flat.slice(i*m,(i+1)*m).join(''));
}
function renderBranch(pivot,branch,hypothetical){
  const pane=document.createElement('section');pane.className='branch-panel';
  const title=document.createElement('h3'), base=branchBefore();
  const model=buildBranchReplay(base,pivot,branch), name=coord(...pivot), mark=colour['WB'[branch.assumption]];
  title.textContent=hypothetical?'假设 '+name+' 为'+mark+(branch.assumption===1?'（A）':'（非 A）')
    :'由 '+name+' 为'+mark+' 继续推理';
  title.className='branch-title';pane.append(title);
  const columns=document.createElement('div');columns.className='branch-columns';pane.append(columns);
  const left=document.createElement('div');left.className='branch-board-wrap';columns.append(left);
  const grid=document.createElement('div');grid.className='branch-board'+(hypothetical?' hypothetical':' confirmed');
  grid.style.setProperty('--branch-cols',base[0].length);grid.setAttribute('role','img');
  left.append(grid);
  const stones=Array.from({length:model.initial.length},()=>{
    const el=document.createElement('span');el.className='branch-square';el.append(document.createElement('i'));grid.append(el);
    return el;
  });
  const right=document.createElement('div');right.className='branch-reading';columns.append(right);
  const scrub=document.createElement('input'), status=document.createElement('p');
  scrub.type='range';scrub.min='0';scrub.max=String(branch.steps.length);scrub.step='1';scrub.value='0';
  scrub.setAttribute('aria-label',title.textContent+'的分支进度');
  scrub.hidden=branch.steps.length===0;
  status.className='branch-position';
  right.append(status,scrub);
  const items=document.createElement('ol'), buttons=[];
  for(const [i,e] of branch.steps.entries()){
    const li=document.createElement('li'), jump=document.createElement('button'), reason=stepReason(e);
    jump.type='button';jump.textContent=eventLabel(e)+'：'+factLabel(e)+(reason?'（'+reason+'）':'');
    jump.onclick=()=>seek(i+1);buttons.push(jump);li.append(jump);items.append(li);
  }
  if(branch.steps.length)right.append(items);
  const cert=branch.detail, hasFailure=!!branch.contradiction;
  const failure=hasFailure?document.createElement('p'):null;
  if(failure){
    failure.className='branch-failure';failure.textContent='矛盾：'+contradictionText(branch);pane.append(failure);
    if(cert?.walls?.length){
      const wall=document.createElement('p');wall.className='caption';
      wall.textContent='把 '+coordIndex(cert.cells[0])+' 所在一侧封住的异色子：'+cert.walls.map(coordIndex).join('、')+'。';
      pane.append(wall);
    }
  }else{
    const note=document.createElement('p');note.className='caption';
    note.textContent=hypothetical?'在这次试探中未发现矛盾。':'这些是确定颜色后实际推出的结论，不再依赖临时假设。';
    pane.append(note);
  }
  function seek(n){
    scrub.value=String(n);
    const state=model.at(n), deps=new Set(state.dependencies);
    if(hasFailure&&n===branch.steps.length){
      for(const i of [...(cert?.cells||[]),...(cert?.walls||[])])deps.add(i);
    }
    stones.forEach((el,i)=>{
      const v=state.colours[i];el.dataset.z=v;
      el.classList.toggle('branch-pivot',i===model.pivot);
      el.classList.toggle('branch-derived',model.assignedAt[i]>0&&model.assignedAt[i]<=n);
      el.classList.toggle('branch-dependency',deps.has(i)||state.previousRelations.has(i));
      el.classList.toggle('branch-relation',state.relations.has(i));
      const flags=[i===model.pivot?(hypothetical?'假设起点':'已确定的起点'):'',
        model.assignedAt[i]>0&&model.assignedAt[i]<=n?'在此支推出':'',deps.has(i)?'本步用到':''].filter(Boolean);
      el.title=coordIndex(i)+' '+colour[v]+(flags.length?' · '+flags.join('、'):'');
    });
    buttons.forEach((button,i)=>button.setAttribute('aria-current',i===n-1?'step':'false'));
    status.textContent=n?'分支第 '+n+' / '+branch.steps.length+' 步'+(hasFailure&&n===branch.steps.length?' · 导出矛盾':'')
      :hypothetical?'仅放入假设，还未推理':'已确定起点，还未继续推理';
    grid.setAttribute('aria-label',title.textContent+'，'+status.textContent);
  }
  scrub.oninput=()=>seek(Number(scrub.value));
  seek(0);
  return pane;
}
$('replayTrial').addEventListener('toggle',()=>{
  const list=$('replayBranches');
  if(!$('replayTrial').open||!visibleTrial||list.childElementCount)return;
  const proof=trialProof(visibleTrial), pivot=visibleTrial.cell;
  if(!proof)return;
  const key=document.createElement('p');key.className='branch-key';
  key.textContent='大红：假设起点；粉红：假设中推出的子或关系；红橙：本步用到的红子、粉子；金色：本步用到的原有子。';
  list.append(key);
  for(const {kind,branch} of proof.phases){
    if(kind==='hypothesis')list.append(renderBranch(pivot,branch,true));
    if(kind==='therefore'){
      const clause=document.createElement('p');clause.className='branch-therefore';
      clause.textContent='因此 '+coord(...pivot)+' 必为'+colour['WB'[branch.assumption]]+'。这颗子已落在主盘上；从主进度条的下一步继续推。';
      list.append(clause);
      const next=document.createElement('button');next.type='button';next.textContent='回主盘继续推理';
      next.className='branch-next';next.disabled=replayNumber>=replay.steps.length;
      next.onclick=()=>{setReplay(replayNumber+1);$('replay').scrollIntoView({block:'nearest'});$('replayRange').focus({preventScroll:true});};
      list.append(next);
    }
  }
  if(proof.kind==='refutation')return;
  const result=document.createElement('section'), name=document.createElement('h3');
  name.className='branch-title';
  name.textContent=proof.kind==='common'?'两种假设共同推出':'两种颜色都不成立';
  result.className='branch-panel branch-result';result.append(name);
  if(proof.kind!=='impossible'){
    const ol=document.createElement('ul');
    for(const fact of replay.steps[replayNumber-1].entries){
      const li=document.createElement('li');li.textContent=factLabel(fact);ol.append(li);
    }
    result.append(ol);
  }
  list.append(result);
});
function renderReplay(){
  const total=replay.steps.length, step=replay.steps[replayNumber-1], range=$('replayRange');
  range.max=String(total);range.value=String(replayNumber);
  const count='第 '+replayNumber+' / '+total+' 步';
  range.setAttribute('aria-valuetext',count+(step?'，'+eventLabel(step.entries[0]):'，原始盘面'));
  $('replayCount').textContent=count+(step?' · 剩 '+step.remaining+' 格':' · 原始盘面');
  $('replayStart').disabled=$('replayPrev').disabled=replayNumber===0;
  $('replayNext').disabled=$('replayEnd').disabled=replayNumber===total;
  $('replayFacts').hidden=!step;
  renderTrial(trials.get(step?.entries[0]?.trial_id)||null);
  if(step){
    const first=step.entries[0], relations=step.entries.filter(e=>e.cells?.length===2).length;
    const description=[step.changes.size?('填 '+step.changes.size+' 格'):'不填色',relations?'新增 '+relations+' 条同异色关系':''].filter(Boolean).join('，');
    const reason=stepReason(first);
    const follow=first.replay_phase==='follow';
    $('replaySummary').textContent=(follow?'主盘续推 · ':'')+'第 '+step.level+' 级 · '+eventLabel(first)+'。'+description+'。'
      +(reason?reason+'。':'')+(follow?'这是原第 '+first.replay_source+' 步的展开，不另计分。':'');
    $('replayItems').replaceChildren(...step.entries.map(e=>{
      const li=document.createElement('li');
      li.textContent=factLabel(e);
      return li;
    }));
  }else{
    $('replaySummary').textContent='还没应用推理。拖动进度条，或点「下一步」。';
    $('replayItems').replaceChildren();
  }
  renderView();
}
function setReplay(n){
  if(!replayActive)return;
  replayNumber=Math.min(replay.steps.length,Math.max(0,n));
  renderReplay();
}
function leaveReplay(){
  replayActive=false;$('replay').hidden=true;$('replayFacts').hidden=true;renderTrial(null);
  renderView();
}
$('openReplay').onclick=()=>{
  if($('openReplay').hidden||!replay?.steps.length)return;
  replayActive=true;$('replay').hidden=false;setReplay(replayNumber);
  $('replay').scrollIntoView({block:'nearest'});
  $('replayRange').focus({preventScroll:true});
};
$('closeReplay').onclick=()=>{
  leaveReplay();$('openReplay').focus();
};
$('replayRange').oninput=()=>setReplay(Number($('replayRange').value));
$('replayStart').onclick=()=>setReplay(0);
$('replayPrev').onclick=()=>setReplay(replayNumber-1);
$('replayNext').onclick=()=>setReplay(replayNumber+1);
$('replayEnd').onclick=()=>setReplay(replay.steps.length);
function showResult(answer){
  result=answer;
  const {summary:s,derived,solutions,steps}=answer;
  differenceIndices.clear();
  if(s.route&&solutions.length===2){
    const x=solutions[0].join(''),y=solutions[1].join('');
    for(let i=0;i<x.length;i++)if(x[i]!==y[i])differenceIndices.add(i);
  }
  const desc=[];
  if(stops[s.stop_reason])desc.push(stops[s.stop_reason]);
  if(s.status==='unsat')desc.push('当前给定不符合阴阳规则。');
  else if(!s.solutions_found&&s.unknown_cells)desc.push('已推至剩 '+s.unknown_cells+' 格。');
  else if(s.goal==='enum')desc.push(s.exhausted?'已穷尽搜索。':'未穷尽搜索。');
  if(s.status==='found_one')desc.push('未验证唯一性。');
  status(names[s.status]||s.status,desc.join('。')||'检查结果与解盘已就绪。');
  const tags=[s.seconds.toFixed(2)+' 秒'];
  if(s.route==='logic')tags.push('基础推理判定');
  else if(s.route==='direct_witnesses')tags.push('直接构造');
  else if(s.route==='sat'&&s.sat_checks)tags.push('SAT 判定');
  else if(s.route==='sat')tags.push('局部见证');
  if(s.prelude?.forwarded)tags.push('转交 '+s.prelude.forwarded+' 格');
  if(s.differing_count)tags.push('两解差 '+s.differing_count+' 格');
  if(s.solutions_found)tags.unshift(s.solutions_found+' 个解见证');
  if(s.difficulty_state==='graded')tags.push('难度 '+s.difficulty.score.toFixed(1));
  else if(s.difficulty_state==='unknown_trial')tags.push('难度未知（用了递归搜索）');
  else if(s.difficulty_state==='skipped_gate'&&s.status!=='unsat')tags.push('未证明唯一，不评分');
  else if(s.mode==='score'&&s.status!=='unsat')tags.push('未完成评分');
  $('facts').replaceChildren(...tags.map(t=>{const el=document.createElement('span');el.textContent=t;return el;}));
  $('facts').hidden=false;
  trials=new Map((answer.trials||[]).map(t=>[t.id,t]));
  replay=buildMainReplay(rows,steps,trials);
  const recorded=replay.steps.length;
  const entryView=replayViewFor(s.status,recorded);
  const opts=[new Option('原始盘面','initial')];
  const hasDerived=s.status!=='unsat'&&derived.join('')!==rows.join('')
    &&!solutions.some(z=>z.join('')===derived.join(''));
  if(entryView==='derived'||hasDerived)opts.push(new Option('逻辑推理盘面','derived'));
  solutions.forEach((_,i)=>opts.push(new Option('解 '+(i+1),String(i))));
  $('view').replaceChildren(...opts);$('view').value=entryView||(opts.length>1?opts[1].value:'initial');
  $('resultActions').hidden=opts.length===1;
  $('proofHint').hidden=false;
  $('proofHint').textContent=recorded
    ? recorded+' 个回放步骤。'+(replay.steps.at(-1).remaining?'回放止于最后一条已记录的推理，不会用搜索结果补上。':'')
    :s.mode==='solve'?'快速求解不记录过程。要回放，请选「逻辑评分」。'
    :'这次没有记录到可回放的逻辑步骤。';
  renderView();
}
function onWorker({data:{id,type,answer,message}}){
  if(id!==active)return;
  if(type==='loading'){status('正在加载引擎','首次运行会下载本地求解引擎。');return;}
  if(type==='running'){clearGuard();status('正在推理','页面仍可操作，必要时可以停止。');return;}
  active=0;clearGuard();setBusy(false);
  if(type==='result')showResult(answer);
  else if(type==='error'){stopWorker();status('求解器载入或运行失败',message,'error');}
}
$('solveForm').onsubmit=e=>{
  e.preventDefault();
  if(active)return;
  resetResult('正在启动','正在准备求解。');renderView();
  active=++serial;setBusy(true);
  try{
    if(!worker){
      worker=new Worker('./worker.js');worker.onmessage=onWorker;
      worker.onerror=()=>{stopWorker();status('无法启动求解器','可重试，或换用支持 WebAssembly 的浏览器。','error');};
      loadingGuard=setTimeout(()=>{stopWorker();status('加载超时','请检查网络后重试。','error');},60000);
    }
    worker.postMessage({id:active,request:{rows,use_gate:useGate(),mode:$('mode').value,goal:$('goal').value,trial:$('trial').value,
      level:Number($('level').value),timeout:Number($('timeout').value),probe_level:Number($('probeLevel').value),probe_steps:Number($('probeSteps').value),
      limit:$('goal').value==='enum'?Number($('limit').value):0,
      verify:!$('verificationLabel').hidden&&$('verify').checked}});
  }catch(e){stopWorker();status('无法启动求解器',e.message,'error');}
};
$('cancel').onclick=()=>{stopWorker();status('已停止','仍保留原始盘面，可以调整设置再运行。');};
render();settings();
