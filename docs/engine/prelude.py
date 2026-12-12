"""Sound, non-branching, time-bounded preprocessing for the uniqueness gate."""
from dataclasses import dataclass
from itertools import product
from math import isfinite
from time import monotonic

from board import Board, Geometry
from gate_engine import Options, classify as old_classify, stripes

DEFAULT_PRELUDE_MS=600.0

_SYMBOLS='.WB'
_TUPLES=[p for p in product((1,2),repeat=4) if p[0]!=p[3] or p[1]!=p[2]]
LUT={}
for givens in product(range(3),repeat=4):
    allowed=[p for p in _TUPLES if all(a==0 or a==b for a,b in zip(givens,p))]
    LUT[givens]=(None if not allowed else
                 tuple(t[0] if min(t)==max(t) else 0 for t in zip(*allowed)))


@dataclass(frozen=True)
class Result:
    state: str
    flat: str
    deduction_counts: dict
    rounds: int
    proof: str | None = None


def propagate(g: Geometry, until: float, *, clock=monotonic) -> Result:
    # Monotone assignments only. An interruption never commits a guess.
    a=[_SYMBOLS.index(z) for z in g.givens]
    unknown=a.count(0)
    used=dict(local=0,articulation=0,unreachable=0)
    rounds=0

    def res(state,proof=None):
        return Result(state,''.join(_SYMBOLS[z] for z in a),used,rounds,proof)

    def set_cell(i,z,method):
        nonlocal unknown
        a[i]=z;unknown-=1;used[method]+=1

    while unknown:
        if clock()>=until:return res('budget')
        rounds+=1
        before=unknown
        for j,(u,v,w,z) in enumerate(g.blocks):
            if not j%64 and clock()>=until:return res('budget')
            moves=LUT[a[u],a[v],a[w],a[z]]
            if moves is None:return res('contradiction','inconsistent_2x2')
            for i,col in zip((u,v,w,z),moves):
                if a[i]==0 and col:set_cell(i,col,'local')
        if unknown!=before:continue

        for col in (1,2):
            if clock()>=until:return res('budget')
            count=a.count(col)
            if not count:continue
            # Choose last known as the root. It cannot itself need a deduction.
            root=max(i for i,z in enumerate(a) if z==col)
            opp=3-col
            n=g.N
            d=[0]*n;low=[0]*n;sub=[0]*n
            needed=bytearray(n);tick=0
            d[root]=low[root]=1;tick=1;sub[root]=1
            # Iterative Tarjan. A full pass is O(V+E); it never commits
            # deductions from an incomplete graph traversal.
            stack=[(root,-1,iter(g.adj[root]))]
            while stack:
                u,parent,near=stack[-1]
                v=next(near,-1)
                if v==-1:
                    stack.pop()
                    if parent>=0:
                        sub[parent]+=sub[u]
                        low[parent]=min(low[parent],low[u])
                        if a[parent]==0 and sub[u] and low[u]>=d[parent]:
                            needed[parent]=1
                elif a[v]!=opp:
                    if d[v]==0:
                        tick+=1;d[v]=low[v]=tick;sub[v]=int(a[v]==col)
                        stack.append((v,u,iter(g.adj[v])))
                        if not tick%128 and clock()>=until:return res('budget')
                    elif v!=parent:
                        low[u]=min(low[u],d[v])
            if sub[root]!=count:return res('contradiction','fixed_colour_separated')
            # Simultaneous deductions may safely be applied one after another.
            for i in range(n):
                if a[i]:continue
                if not d[i]:set_cell(i,opp,'unreachable')
                elif needed[i]:set_cell(i,col,'articulation')
        if unknown==before:return res('stalled')
    return res('complete')


def classify_hybrid(board:Board,options:Options=Options(),seeds=(), *,
                    prelude_ms:float=DEFAULT_PRELUDE_MS, forward:bool | str="auto"):
    """Default path: cheap witnesses → elementary logic → SAT on proven givens."""
    if not isfinite(prelude_ms) or prelude_ms<0:
        raise ValueError('预处理预算应为非负有限毫秒数')
    if forward not in ('auto', True, False):raise ValueError('invalid handoff policy')
    if prelude_ms==0:
        result=old_classify(board,options,seeds)
        return {**result,'route':'legacy_gate','prelude':{'state':'disabled','seconds':0,'deductions':0}}
    t0=monotonic();deadline=t0+options.seconds
    g=Geometry(board)
    early=[];methods=[];at=[]
    stats={'state':'not_started','seconds':0,'deductions':0,'forwarded':0}
    def add(s,method):
        if s not in early and g.validate(s):
            early.append(s);methods.append(method);at.append(monotonic()-t0)
    def finish(status,proof,route):
        diff=([[i//g.m+1,i%g.m+1] for i,(a,b) in enumerate(zip(*early)) if a!=b]
              if len(early)==2 else [])
        return dict(status=status,proof=proof,allow_followup=status=='unique',route=route,prelude=stats,
                    witnesses=[g.row_strings(s) for s in early],differing_cells=diff,
                    witness_methods=methods,witness_elapsed_seconds=at,time_first_seconds=at[0] if at else None,
                    first_to_second_seconds=at[1]-at[0] if len(at)==2 else None,
                    seconds=monotonic()-t0,backend_seconds=0,sat_checks=0,sat_checks_before_first=0,
                    sat_checks_after_first=0,colour_cuts=0,dual_cuts=0)
    for seed in seeds:
        if monotonic()>=deadline:break
        add(seed,'provided_witness')
        if len(early)==2:return finish('multiple','two_valid_witnesses','direct_witnesses')
    if options.shortcuts:
        for w in stripes(g):
            if monotonic()>=deadline:break
            add(w,'stripe_construction')
            if len(early)==2:return finish('multiple','two_valid_witnesses','direct_witnesses')

    begin=monotonic()
    p=propagate(g,min(deadline,begin+prelude_ms/1000))
    stats.update(state=p.state,seconds=monotonic()-begin,rounds=p.rounds,
                 deductions=sum(p.deduction_counts.values()),deduction_counts=p.deduction_counts)
    if p.state=='complete':
        if not g.validate(p.flat):
            if early:raise RuntimeError('logically inconsistent board conflicts with verified witness')
            return finish('unsat','forced_complete_board_invalid','logic')
        if early and (len(early)!=1 or early[0]!=p.flat):
            raise RuntimeError('unique logic proof conflicts with verified witness')
        add(p.flat,'logic')
        return finish('unique','all_cells_logically_forced_and_verified','logic')
    if p.state=='contradiction':
        if early:raise RuntimeError('logic contradiction conflicts with verified witness')
        return finish('unsat',p.proof,'logic')
    remaining=deadline-monotonic()
    if remaining<=0:
        return finish('unknown_one' if early else 'unknown_zero','time_limit','prelude_timeout')

    # A few redundant givens need not make a particular SAT search faster;
    # they can change branching, and even which witness seeds the second search.
    # Preserve the original search in this low-progress case by default.
    threshold=max(8,(len(g.free)+3)//4)
    use_derived=forward is True or (forward=='auto' and stats['deductions']>=threshold)
    work=Board(tuple(g.row_strings(p.flat))) if use_derived and p.flat!=g.givens else board
    stats.update(forwarded=stats['deductions'] if work is not board else 0,
                 handoff='derived' if work is not board else 'original',
                 auto_forward_threshold=threshold)

    t_backend=monotonic()-t0
    answer=old_classify(work, Options(remaining,options.max_checks,options.shortcuts,options.dual_cuts), early)
    abs_at=[z+t_backend for z in answer['witness_elapsed_seconds']]
    for j,s in enumerate(answer['witnesses']):
        v=''.join(s)
        if not g.validate(v):
            raise RuntimeError('back-end witness violates original puzzle')
        if v in early:
            i=early.index(v);abs_at[j]=at[i]
            answer['witness_methods'][j]=methods[i]
    answer.update(prelude=stats,route='sat',backend_seconds=answer['seconds'],
                  seconds=monotonic()-t0,witness_elapsed_seconds=abs_at,
                  time_first_seconds=abs_at[0] if abs_at else None,
                  first_to_second_seconds=abs_at[1]-abs_at[0] if len(abs_at)==2 else None)
    return answer
