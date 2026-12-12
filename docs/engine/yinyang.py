"""Compatible score mode and configurable search for the v4 Yin-Yang engine."""
import argparse
from collections import Counter, defaultdict
from copy import copy
from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
from time import perf_counter, process_time

from catalogue_table import apply_table, open_cache, save_cache
from contradiction import Contradiction
from graded_solver import GradedSolver, LEVEL_NAMES, load_puzzle
import legacy_graded_solver as legacy

LEVEL_NAMES[0]='无推理'
LEVEL_NAMES[8]=legacy.LEVEL_NAMES[8]='单层双向试探'
SHALLOW_TRIALS=('look','common','hybrid')


class BudgetExceeded(Exception):
    pass


@dataclass
class Config:
    mode: str = 'score'
    trial: str = 'none'
    goal: str = 'one'
    max_level: int = 7
    max_clues: int = 6
    top: int = 6
    probe_level: int = 2
    limit: int = 0
    timeout: float = 0
    nodes: int = 0
    table: bool = True
    profile: bool = False
    skip: tuple = ()
    skip_rules: tuple = ()
    probe_steps: int = 0  # per branch; 0 keeps existing saturation semantics


class RunState:
    def __init__(self,cfg):
        self.cfg=cfg
        self.start=perf_counter()
        self.ncalls=0
        self.probes=0
        self.look_calls=0
        self.stats=defaultdict(lambda:[0,0,0.0,0.0])
        self.reason=None

    def check(self):
        if self.cfg.timeout and perf_counter()-self.start >= self.cfg.timeout:
            raise BudgetExceeded('time')

    def visit(self,probe=False):
        self.check()
        if self.cfg.nodes and self.ncalls+self.probes>=self.cfg.nodes:
            raise BudgetExceeded('nodes')
        if probe:self.probes+=1
        else:self.ncalls+=1

    def measure(self,label,f,*args):
        if not self.cfg.profile:return f(*args)
        t=perf_counter();cpu=process_time()
        before=len(f.__self__.log) if hasattr(f,'__self__') else 0
        self.stats[label][0]+=1
        try:
            result=f(*args)
            if hasattr(f,'__self__') and len(f.__self__.log)>before:self.stats[label][1]+=1
            return result
        except Contradiction:
            self.stats[label][1]+=1
            raise
        finally:
            self.stats[label][2]+=perf_counter()-t
            self.stats[label][3]+=process_time()-cpu


class Engine(GradedSolver):
    def __init__(self,rows,patterns,cfg):
        self.state=RunState(cfg)
        self.fast=cfg.mode=='solve'
        self.tables={}
        self.trial_used=False
        self.trial_log=[]
        self.probe_fail=None
        super().__init__(rows,patterns,cfg.max_level,cfg.max_clues)

    def fork(self):
        b=copy(self)
        for k in ('cells','edge_state','log','rounds','applications'):
            setattr(b,k,getattr(self,k)[:])
        for k in ('extra','cell_source','edge_source','pair_source','level_uses'):
            setattr(b,k,getattr(self,k).copy())
        # Boundary model lists are immutable between replacements; the shared
        # topology, and catalogue setup, never change after initialization.
        b.tables={}
        b.trial_log=[]
        b.fast=True
        return b

    def sources(self,reason):
        return [] if self.fast else super().sources(reason)

    def annotate(self,start,deps):
        if not self.fast:return super().annotate(start,deps)

    def edge(self,e,z,reason):
        # The inherited constructor temporarily installs parity restrictions
        # before v4 clears them. Start directly with v4's intended assumptions.
        if self.phase=='initial' and reason.get('rule')=='boundary_parity':
            return False
        return super().edge(e,z,reason)

    def cell(self,u,colour,reason):
        added=super().cell(u,colour,reason)
        if added:
            for table in self.tables.values():
                if table is not None:table.add(u,colour)
        return added

    def apply_patterns_legacy(self,sizes):
        return super().apply_patterns(sizes)

    def apply_patterns(self,sizes):
        if self.state.cfg.table:
            return apply_table(self,sizes, self.fast)
        return super().apply_patterns(sizes)

    def basic_2x2(self):
        if not self.fast:return super().basic_2x2()
        old=len(self.log)
        for b in self.blocks:
            if all(self.cells[u]>=0 for u in b):continue
            self.forced_cells(b,self.basic_allowed(b),{'rule':'basic_2x2','block':list(b)})
        return len(self.log)>old

    def record_application(self,level,old):
        if not self.fast:return super().record_application(level,old)

    def raw_check(self):
        """Validate complete local blocks and independently check colour reachability."""
        for u,v,w,z in self.blocks:
            a,b,c,d=self.cells[u],self.cells[v],self.cells[w],self.cells[z]
            if min(a,b,c,d)>=0 and (a==b==c==d or a==d and b==c):
                exc=Contradiction('invalid 2x2')
                if getattr(self,'capture_probe_failure',False):
                    exc.replay_detail=dict(code='invalid_2x2',cells=[u,v,w,z],
                                           form='monochrome' if a==b else 'checkerboard')
                raise exc
        complete=-1 not in self.cells
        for colour in (0,1):
            targets={u for u,z in enumerate(self.cells) if z==colour}
            if not targets:
                if complete:raise Contradiction('missing colour')
                continue
            r=next(iter(targets));seen={r};q=[r]
            for u in q:
                for v in self.neighbours[u]:
                    if v not in seen and self.cells[v]!=1-colour:seen.add(v);q.append(v)
            if not targets<=seen:
                exc=Contradiction('known colour cannot connect')
                if getattr(self,'capture_probe_failure',False):
                    exc.replay_detail=self.replay_separation(colour,r,min(targets-seen),seen)
                raise exc
        if complete:
            for u,v,a,b in self.edges:
                e=self.by_pair[min(u,v),max(u,v)]
                if self.edge_state[e]>=0 and self.edge_state[e]!=(self.cells[u]^self.cells[v]):
                    raise Contradiction('inconsistent complete board edge')
            if any(z!=self.cells[u]^self.cells[v] for (u,v),z in self.extra.items()):
                raise Contradiction('inconsistent complete board relation')
        return complete

    def propagate_v4(self,cap=None,step_cap=0):
        cap=min(7,self.max_level) if cap is None else min(7,cap,self.max_level)
        skip=self.state.cfg.skip
        order=range(1,cap+1) if not self.fast else [i for i in (1,3,4,2,6,5,7) if i<=cap]
        self.raw_check()
        steps=0
        while -1 in self.cells and (not step_cap or steps<step_cap):
            changed=False
            for lev in order:
                if lev in skip:continue
                self.state.check()
                old=len(self.log)
                self.state.measure('level_'+str(lev),self.run_level,lev)
                if len(self.log)>old:
                    self.record_application(lev,old)
                    steps+=1
                    changed=True
                    break
            if not changed:break
        status=self.raw_check()
        self.dsu()  # reject inconsistent chains even when capped or stalled
        return status

    def rank_cells(self):
        d=self.dsu()
        blocks=[0]*self.N
        for b in self.blocks:
            k=sum(self.cells[u]>=0 for u in b)
            for u in b:
                if self.cells[u]<0:blocks[u]+=k*k
        def score(u):
            neighbours=sum(self.cells[v]>=0 for v in self.neighbours[u])
            root,_=d.find(u)
            return (24*neighbours + blocks[u] + 8*(u in self.bpos)
                    + 12*min(12,d.size[root]-1))
        return sorted((u for u,z in enumerate(self.cells) if z<0),key=lambda u:(-score(u),u))

    def set_trial(self,u,z,reason):
        self.current_tier=8
        self.phase='trial'
        return self.cell(u,z,reason)

    def probe(self,u,z):
        self.state.visit(probe=True)
        b=self.fork()
        b.capture_probe_failure=not self.fast
        try:
            b.set_trial(u,z,{'rule':'trial_assumption'})
            b.propagate_v4(self.state.cfg.probe_level,self.state.cfg.probe_steps)
            return b
        except Contradiction as exc:
            b.probe_fail=str(exc)
            if not self.fast:
                b.probe_failure=getattr(exc,'replay_detail',None)
                raw=exc.args[0]
                if b.probe_failure is None and isinstance(raw,tuple):
                    code=raw[0]
                    if code=='no local completion':
                        b.probe_failure=(dict(code='no_local',cells=list(raw[1])) if len(raw)==2
                                         else dict(code='no_local',window=list(raw[1:])))
                    elif code=='cell contradiction':
                        r,c=raw[1]
                        i=r*self.m+c
                        b.probe_failure=dict(code='cell_conflict',cells=[i],colour=raw[2],
                            previous=b.cells[i],rule=raw[3].get('rule'))
                    elif code in ('pair contradiction','parity conflict','interface contradiction'):
                        pair=list(b.edges[raw[1]][:2]) if code=='interface contradiction' else list(raw[1:3])
                        different=raw[2] if code=='interface contradiction' else raw[3]
                        b.probe_failure=dict(code='relation_conflict',cells=pair,different=different)
                    elif code=='colour disconnected':
                        b.probe_failure=dict(code='disconnected_abstract',colour=raw[1])
            return b

    def joint_relations(self,a,b):
        """Return a spanning forest for parity relations entailed in both branches."""
        da,db=a.dsu(),b.dsu()
        seen={}
        for u in range(self.N):
            if self.cells[u]>=0:continue
            ra,xa=da.find(u);rb,xb=db.find(u)
            key=(ra,rb,xa^xb)
            if key in seen:
                v,x=seen[key]
                yield v,u,x^xa
            else:seen[key]=(u,xa)

    def lookahead(self,ranked,common_only=False):
        self.state.look_calls+=1
        best=(0,ranked[0])
        original_unknown=self.cells.count(-1)
        for u in ranked[:self.state.cfg.top]:
            pa,pb=self.probe(u,0),self.probe(u,1)
            a=None if pa.probe_fail is not None else pa
            b=None if pb.probe_fail is not None else pb
            def record_probe():
                if not self.fast:
                    self.trial_log.append(dict(id=len(self.trial_log)+1, cell=[u//self.m+1,u%self.m+1],
                        branches=[dict(assumption=z, contradiction=probe.probe_fail,
                                       detail=getattr(probe,'probe_failure',None),
                                       steps=probe.log[parent_steps:]) for z,probe in enumerate((pa,pb))]))
            parent_steps=len(self.log)
            if a is None and b is None:
                record_probe()
                self.trial_used=True
                raise Contradiction('both trial colours impossible')
            if common_only and (a is None or b is None):continue
            old=len(self.log)
            pair_dsu=self.dsu()
            reason={'rule':'trial_common' if a and b else 'trial_contradiction',
                    'trial_cell':[u//self.m+1,u%self.m+1],
                    'trial_id':len(self.trial_log)+1 if not self.fast else None,
                    'impossible_colour':0 if a is None else 1 if b is None else None}
            self.current_tier=8
            self.phase='trial'
            if a is None or b is None:
                branch=a or b
                for i,z in enumerate(branch.cells):
                    if z>=0 and self.cells[i]<0:self.cell(i,z,reason)
                for e,z in enumerate(branch.edge_state):
                    if z>=0:self.pair(*self.edges[e][:2],z,pair_dsu,reason)
                for (v,w),z in branch.extra.items():self.pair(v,w,z,pair_dsu,reason)
            else:
                for i,(x,y) in enumerate(zip(a.cells,b.cells)):
                    if x==y and x>=0 and self.cells[i]<0:self.cell(i,x,reason)
                for v,w,z in self.joint_relations(a,b):self.pair(v,w,z,pair_dsu,reason)
                gain=(1+original_unknown-a.cells.count(-1))*(1+original_unknown-b.cells.count(-1))
                if gain>best[0]:best=gain,u
            if len(self.log)>old:
                record_probe()
                self.trial_used=True
                self.record_application(8,old)
                return True,u
        return False,best[1]


def profile_rule(name):
    method=getattr(Engine,name)
    def invoke(self,*args):
        if name in self.state.cfg.skip_rules:return False
        return self.state.measure(name,method.__get__(self,Engine),*args)
    return invoke


PROFILABLE_RULES=('basic_2x2','single_exit','plain_connectivity','simple_boundary',
              'boundary_segments','boundary_colours_only','apply_patterns',
              'windows_4x4_3x5','exit_connectivity_patterns','relation_closure',
              'boundary_level1','loop_step','basic_connectivity','dual_cuts',
              'rectangle_balance')
for _rule in PROFILABLE_RULES:
    setattr(Engine,_rule,profile_rule(_rule))


def run(rows,patterns,cfg, verification_trial=None):
    s=Engine(rows,patterns,cfg)
    stats=s.state
    solutions=[]
    seen=set()
    solved_logically=False
    graded_with_shallow=False
    recursive_guess_in_grade=False
    exhausted=False
    search_started=False
    contradiction=None
    stopped=None

    def witness(board):
        bits=tuple(board.cells)
        if bits not in seen:
            seen.add(bits);solutions.append(bits)
        return (cfg.goal=='one' or cfg.goal=='unique' and len(solutions)>=2
                or cfg.goal=='enum' and cfg.limit>0 and len(solutions)>=cfg.limit)

    def propagate_and_probe(b,trial,already=False):
        if not already and b.propagate_v4():return True,None
        while True:
            ranked=b.rank_cells()
            if not ranked:return True,None
            if trial not in SHALLOW_TRIALS:return False,ranked[0]
            changed,u=b.lookahead(ranked,common_only=trial=='common')
            if not changed:return False,u
            if b.propagate_v4():return True,None

    def dfs(b,trial,u=None,for_grade=False):
        nonlocal recursive_guess_in_grade
        if u is None:
            stats.visit()
            try:
                done,u=propagate_and_probe(b,trial)
                if done:return witness(b)
            except Contradiction:
                return False
        z=sum(b.cells[v]==1 for v in b.neighbours[u])>=sum(b.cells[v]==0 for v in b.neighbours[u])
        if solutions:z=1-solutions[0][u]  # prefer a different second witness
        for c in (int(z),1-int(z)):
            child=b.fork()
            if for_grade:recursive_guess_in_grade=True
            try:child.set_trial(u,c,{'rule':'trial_assumption'})
            except Contradiction:continue
            if dfs(child,trial,for_grade=for_grade):return True
        return False

    try:
        stats.visit()
        logic_complete=s.propagate_v4()
        solved_logically=logic_complete
        trial=cfg.trial
        if logic_complete:
            witness(s);exhausted=True
        else:
            if trial in SHALLOW_TRIALS:
                done,u=propagate_and_probe(s,trial,already=True)
                if done:
                    graded_with_shallow=s.trial_used
                    witness(s);exhausted=True
            else:u=None
            if not exhausted:
                tree=verification_trial or trial
                if tree in ('dfs','hybrid'):
                    search_started=True
                    # Keep the grading board and its log independent from search.
                    stopped_by_goal=dfs(s.fork(),tree,u if not verification_trial else None,
                                        for_grade=(cfg.mode=='score' and not verification_trial))
                    exhausted=not stopped_by_goal
                    if stopped_by_goal and cfg.goal=='enum':stopped='solution_limit'
                else:stopped='logic_stalled'
    except Contradiction as e:
        # At the root, all applied inferences are unconditional.
        contradiction=str(e)
        exhausted=True
    except BudgetExceeded as e:
        stopped=str(e)

    count=len(solutions)
    if count>=2:status='multiple'
    elif exhausted:status='unique' if count else 'unsat'
    elif count:status='found_one' if cfg.goal=='one' else 'uniqueness_unknown'
    else:status='unknown'

    rateable=(solved_logically or graded_with_shallow) and not recursive_guess_in_grade and not contradiction
    pure_grade=s.difficulty() if cfg.mode=='score' and rateable else None
    if status=='unsat':difficulty_state='not_applicable'
    elif cfg.mode=='solve':difficulty_state='not_requested'
    elif pure_grade is not None:difficulty_state='graded'
    elif recursive_guess_in_grade:difficulty_state='unknown_trial'
    else:difficulty_state='unknown'
    summary=dict(mode=cfg.mode,goal=cfg.goal,trial=cfg.trial,verification_trial=verification_trial,
                 status=status,solutions_found=count,exhausted=exhausted,stop_reason=stopped,
                 contradiction=contradiction,solved_logically=solved_logically,
                 difficulty=pure_grade,difficulty_state=difficulty_state,
                 rating_version='v4', scoring_policy='v4-plus-shallow-8',
                 search_started=search_started, trial_in_grade=s.trial_used or recursive_guess_in_grade,
                 shallow_in_grade=s.trial_used, recursive_search_in_grade=recursive_guess_in_grade,
                 solved_by_rated_rules=bool(pure_grade is not None), probe_steps=cfg.probe_steps,
                 applications_by_level={str(i):s.level_uses[i] for i in range(1,9)},
                 applications=s.applications,unknown_cells=s.cells.count(-1),
                 nodes=stats.ncalls,probes=stats.probes,lookahead_rounds=stats.look_calls,
                 seconds=perf_counter()-stats.start)
    summary.update(solved=bool(solutions),rows=s.n,cols=s.m,
                   initial_givens=sum(x>=0 for x in s.initial),
                   deduced_cells=sum(a<0<=b for a,b in zip(s.initial,s.cells)),
                   human_difficulty_calibrated=False,
                   partial_max_level=max((lev for lev in range(1,9) if s.level_uses[lev]),default=0),
                   max_base_level=cfg.max_level, max_allowed_level=(8 if cfg.trial in SHALLOW_TRIALS else cfg.max_level))
    if cfg.mode=='score':
        usage={};exit_usage={}
        apps={}
        for e in s.log:
            if 'application' in e:apps.setdefault(e['application'],e)
        for e in apps.values():
            if e['rule']=='catalogue_pattern':
                item=usage.setdefault(str(e['pattern']),{'clue_count':e['clue_count'],'applications':0})
                item['applications']+=1
            if e['rule']=='exit_connectivity_pattern':
                item=exit_usage.setdefault(e['exit_pattern'],{'weight':e['weight'],'exit_count':e['exit_count'],'applications':0})
                item['applications']+=1
        summary.update(catalogue_pattern_usage=usage,exit_pattern_usage=exit_usage,
                       six_clue_catalogue_applications=sum(v['applications'] for v in usage.values() if v['clue_count']==6),
                       exit_pattern_applications=sum(v['applications'] for v in exit_usage.values()))
    if cfg.profile:
        summary['profile']={k:dict(calls=a,successful=b,seconds=t,cpu_seconds=cpu) for k,(a,b,t,cpu) in sorted(stats.stats.items())}
        summary['deductions_by_rule']=dict(Counter(e['rule'] for e in s.log))
    return s,solutions,summary


@lru_cache(maxsize=7)
def load_patterns(max_clues):
    return tuple(p for p in json.loads(Path(__file__).with_name('patterns.json').read_text())['boards'] if len(p['clues'])<=max_clues)


def save_result(inp,out,cfg,verification_trial):
    rows,n,m=load_puzzle(inp)
    s,sols,report=run(rows,load_patterns(cfg.max_clues),cfg,verification_trial)
    out.mkdir(exist_ok=True,parents=True)
    def grid(values):
        return [''.join('WB'[x] if x>=0 else '.' for x in values[i*m:(i+1)*m]) for i in range(n)]
    (out/'result.txt').write_text(f'{n} {m}\n'+'\n'.join(grid(sols[0] if sols else s.cells))+'\n')
    (out/'summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    (out/'log.json').write_text(json.dumps(s.log if cfg.mode=='score' else [],ensure_ascii=False,indent=2))
    (out/'trials.json').write_text(json.dumps(s.trial_log,ensure_ascii=False,indent=2))
    (out/'solutions.json').write_text(json.dumps([grid(z) for z in sols],ensure_ascii=False,indent=2))
    (out/'difficulty.txt').write_text(json.dumps({k:report[k] for k in ('rating_version','difficulty','difficulty_state','applications_by_level')},ensure_ascii=False,indent=2))
    print(json.dumps({k:report[k] for k in ('status','solutions_found','stop_reason','difficulty','difficulty_state','seconds')},ensure_ascii=False))
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('input',type=Path,nargs='+')
    p.add_argument('--out',type=Path,default=Path('yinyang_result'))
    p.add_argument('--mode',choices=('score','solve'),default='score')
    p.add_argument('--trial',choices=('none','look','common','dfs','hybrid'),default=None,
                   help='default: look for score, none for solve; common only merges facts from two non-contradictory branches')
    p.add_argument('--goal',choices=('one','unique','enum'),default='one')
    p.add_argument('--verification-trial',choices=('dfs','hybrid'),help='separate search without trial in the scoring log')
    p.add_argument('--max-level',type=int,choices=range(1,8),default=7)
    p.add_argument('--max-clues',type=int,choices=range(7),default=6)
    p.add_argument('--top',type=int,default=6)
    p.add_argument('--probe-level',type=int,choices=range(1,8),default=2)
    p.add_argument('--probe-steps',type=int,default=0,help='maximum base rule invocations per branch, 0 = until stalled or solved')
    p.add_argument('--limit',type=int,default=0,help='maximum witnesses when enumerating; 0 = no limit')
    p.add_argument('--timeout',type=float,default=0,help='seconds per puzzle; 0 = no limit')
    p.add_argument('--nodes',type=int,default=0,help='search/probe budget; 0 = no limit')
    p.add_argument('--skip-level',type=int,choices=range(1,8),action='append',default=[])
    p.add_argument('--skip-rule',choices=PROFILABLE_RULES,action='append',default=[])
    p.add_argument('--no-table',action='store_true')
    p.add_argument('--table-cache',type=Path,help='reuse a local ternary table cache across runs')
    p.add_argument('--profile',action='store_true')
    a=p.parse_args()
    if a.trial is None:a.trial='look' if a.mode=='score' else 'none'
    if a.top<=0 or min(a.limit,a.timeout,a.nodes,a.probe_steps)<0 or not __import__('math').isfinite(a.timeout):
        p.error('top must be positive and budgets finite and nonnegative')
    if a.limit and a.goal!='enum':p.error('--limit requires --goal enum')
    if a.verification_trial and (a.goal=='one' or a.trial in ('dfs','hybrid')):
        p.error('--verification-trial needs a unique/enum goal and a non-recursive main trial policy')
    cfg=Config(a.mode,a.trial,a.goal,a.max_level,a.max_clues,a.top,a.probe_level,a.limit,
               a.timeout,a.nodes,not a.no_table,a.profile,tuple(a.skip_level),tuple(a.skip_rule),a.probe_steps)
    if a.table_cache:
        if a.no_table:p.error('--table-cache conflicts with --no-table')
        protected={Path(__file__).resolve(),Path(__file__).with_name('patterns.json').resolve(),
                   Path(__file__).with_name('exit_patterns.json').resolve(),*(f.resolve() for f in a.input)}
        if a.table_cache.resolve() in protected:p.error('cache cannot replace code, catalogue, or puzzle input')
        if not a.table_cache.name.endswith('.cache.json'):
            p.error('cache filename must end with .cache.json')
        try:open_cache(a.table_cache)
        except ValueError as error:p.error(str(error))
    for i,f in enumerate(a.input):
        save_result(f,a.out if len(a.input)==1 else a.out/f'{i+1:03d}_{f.stem}',cfg,a.verification_trial)
    if a.table_cache:save_cache(a.table_cache)


if __name__=='__main__':
    main()
