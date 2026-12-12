"""Uniqueness-first Yin-Yang solver. A found witness is always verified directly."""
from dataclasses import dataclass
from math import ceil, isfinite
from time import monotonic

from board import Board, Geometry


@dataclass(frozen=True)
class Options:
    seconds: float=60.0
    max_checks: int=0      # rollback-free test/debug budget; 0 means no such cap
    shortcuts: bool=True
    dual_cuts: bool=True

    def __post_init__(self):
        if not isfinite(self.seconds) or self.seconds<=0 or self.max_checks<0:
            raise ValueError('预算必须为正的有限秒数；SAT 次数上限不得为负')


def opposite(z):
    return 'B' if z=='W' else 'W'


def stripes(g):
    """Alternating interior rows (or columns), joined by opposite-colour rails."""
    for vertical in (False,True):
        for phase in (0,1):
            for rail in 'WB':
                def color(r,c):
                    a,b,k=(c,r,g.n) if vertical else (r,c,g.m)
                    if b==0:return rail
                    if b==k-1:return opposite(rail)
                    return 'WB'[(a+phase)&1]
                yield ''.join(color(r,c) for r in range(g.n) for c in range(g.m))


def symmetry(g,s):
    def at(r,c):return s[r*g.m+c]
    transforms=[lambda r,c:(r,c),lambda r,c:(g.n-1-r,c),
                lambda r,c:(r,g.m-1-c),lambda r,c:(g.n-1-r,g.m-1-c)]
    if g.n==g.m:
        transforms += [lambda r,c:(c,r),lambda r,c:(g.n-1-c,r),
                       lambda r,c:(c,g.m-1-r),lambda r,c:(g.n-1-c,g.m-1-r)]
    for f in transforms:
        t=''.join(at(*f(r,c)) for r in range(g.n) for c in range(g.m))
        for a in (t,''.join(map(opposite,t))):
            # We only need this transformed witness to match givens, not
            # that the transformation stabilizes the entire puzzle.
            if a!=s:yield a


def nearby(g,s,deadline):
    """Try one flip and adjacent pairs; a local filter never proves uniqueness."""
    free=set(g.free)
    interface=[i for i in g.free if any(s[v]!=s[i] for v in g.adj[i])]
    b=list(s)
    tried=set()

    def attempt(indices):
        for i in indices:b[i]=opposite(b[i])
        ok=not any(g.bad_quad(*(b[j] for j in q)) for i in indices for q in g.around[i])
        candidate=''.join(b) if ok else None
        for i in indices:b[i]=s[i]
        if candidate is not None and g.validate(candidate):return candidate
        return None

    for count in (1,2):
        for i in interface:
            for ix in ([(i,)] if count==1 else [tuple(sorted((i,j))) for j in g.adj[i] if j in free]):
                if monotonic()>=deadline:return None
                if ix in tried:continue
                tried.add(ix)
                candidate=attempt(ix)
                if candidate is not None:return candidate
    return None


class Model:
    def __init__(self,geom,dual):
        import z3
        self.z=z3;self.g=geom
        self.s=z3.Tactic('sat').solver()
        self.x=[z3.Bool('b'+str(i)) for i in range(geom.N)]
        self.nx=[z3.Not(b) for b in self.x]
        self.diff={}
        self.use_dual=dual
        self.color_cuts=self.dual_cuts=0
        self.cut_keys=set()
        for i,b in enumerate(geom.givens):
            if b!='.':self.s.add(self.lit(i,b))
        for quad in geom.blocks:
            for mask in (0,15,6,9):
                self.s.add(z3.Or(*(self.nx[u] if mask>>j&1 else self.x[u] for j,u in enumerate(quad))))
        rims=[self.edge(u,geom.rim[(i+1)%len(geom.rim)]) for i,u in enumerate(geom.rim)]
        self.s.add(z3.AtMost(*rims,2))

    def lit(self,u,c):return self.x[u] if c=='B' else self.nx[u]

    def edge(self,u,v):
        k=min(u,v),max(u,v)
        if k not in self.diff:self.diff[k]=self.z.Xor(self.x[u],self.x[v])
        return self.diff[k]

    def block(self,bits):
        self.s.add(self.z.Or(*(self.lit(i,opposite(bits[i])) for i in self.g.free)))

    def disconnected_colour(self,bits,col):
        geom=self.g
        cc=geom.components(bits,col)
        if len(cc)==1:return False
        # An arbitrary root is *conditional*, unlike an actual colour given.
        g=geom.first_given[col]
        anchor=next((j for j,ls in enumerate(cc) if g in ls),0) if g>=0 else 0
        r=g if g>=0 else cc[anchor][0]
        for j,ls in enumerate(cc):
            if j==anchor:continue
            a=next((u for u in ls if geom.givens[u]==col),ls[0])
            outside=sorted({v for u in ls for v in geom.adj[u] if bits[v]!=col})
            key=(col,a,r,tuple(outside))
            if key in self.cut_keys:continue
            self.cut_keys.add(key)
            clause=[self.lit(v,col) for v in outside]
            if geom.givens[a]!=col:clause.append(self.lit(a,opposite(col)))
            if geom.givens[r]!=col:clause.append(self.lit(r,opposite(col)))
            self.s.add(self.z.Or(*clause))
            self.color_cuts+=1
        return True

    def cut_dual(self,bits):
        gg=self.g
        par=list(range(gg.F))
        def root(u):
            while u!=par[u]:par[u]=par[par[u]];u=par[u]
            return u
        for a,b,u,v in gg.dual:
            if bits[u]!=bits[v]:par[root(a)]=root(b)
        roots={root(a) for a in range(gg.F)}
        if len(roots)==1:return
        groups={r:[] for r in roots}
        for a,b,u,v in gg.dual:
            a,b=root(a),root(b)
            if a!=b:
                pair=min(u,v),max(u,v)
                groups[a].append(pair);groups[b].append(pair)
        for border in groups.values():
            k=tuple(sorted(border))
            if not k or k in self.cut_keys:continue
            self.cut_keys.add(k)
            self.s.add(self.z.Or(*(self.edge(u,v) for u,v in k)))
            self.dual_cuts+=1

    def one_check(self,seconds):
        z=self.z
        self.s.set(timeout=min(2**31-1,max(1,ceil(seconds*1000))))
        stat=self.s.check()
        if stat==z.unsat:return ('unsat',None)
        if stat==z.unknown:return ('unknown',self.s.reason_unknown())
        model=self.s.model()
        answer=''.join('B' if z.is_true(model.eval(x,model_completion=True)) else 'W' for x in self.x)
        return ('sat',answer)


def classify(board:Board,options:Options=Options(),seeds=()):
    start=monotonic()
    end=start+options.seconds
    gg=Geometry(board)
    witnesses=[]
    methods=[]
    times=[]
    checks=0
    check_times=[0,0]
    model=None

    def add(b,method):
        if b not in witnesses and gg.validate(b):
            witnesses.append(b);methods.append(method);times.append(monotonic()-start)
    def done(status,detail):
        delta=[]
        if len(witnesses)==2:
            delta=[[i//gg.m+1,i%gg.m+1] for i,(a,b) in enumerate(zip(*witnesses)) if a!=b]
        return dict(status=status,proof=detail,allow_followup=status=='unique',
                    witnesses=[gg.row_strings(s) for s in witnesses],differing_cells=delta,
                    witness_methods=methods,witness_elapsed_seconds=times,
                    time_first_seconds=times[0] if times else None,
                    first_to_second_seconds=times[1]-times[0] if len(times)==2 else None,
                    seconds=monotonic()-start,sat_checks=checks,
                    sat_checks_before_first=check_times[0],sat_checks_after_first=check_times[1],
                    colour_cuts=model.color_cuts if model else 0,dual_cuts=model.dual_cuts if model else 0)

    def unknown(reason):
        return done('unknown_one' if witnesses else 'unknown_zero',reason)

    def local():
        if not witnesses or not options.shortcuts:return
        a=witnesses[0]
        for b in symmetry(gg,a):
            if monotonic()>=end:return
            add(b,'symmetry')
            if len(witnesses)==2:return
        remaining=end-monotonic()
        b=nearby(gg,a,min(end,monotonic()+min(.12,remaining*.12)))
        if b is not None:add(b,'local_flip')

    invalid=gg.quick_impossible()
    if invalid:return done('unsat',invalid)
    for seed in seeds:
        if monotonic()>=end:return unknown('time_limit')
        add(seed,'provided_witness')
        if len(witnesses)==2:return done('multiple','two_valid_witnesses')
    if options.shortcuts:
        for b in stripes(gg):
            if monotonic()>=end:return unknown('time_limit')
            add(b,'stripe_construction')
            if len(witnesses)==2:return done('multiple','two_valid_witnesses')
        local()
        if len(witnesses)==2:return done('multiple','two_valid_witnesses')
    if monotonic()>=end:return unknown('time_limit')

    model=Model(gg,options.dual_cuts)
    if witnesses:model.block(witnesses[0])
    while True:
        remain=end-monotonic()
        if remain<=0:return unknown('time_limit')
        if options.max_checks and checks>=options.max_checks:return unknown('check_limit')
        checks+=1;check_times[bool(witnesses)]+=1
        status,data=model.one_check(remain)
        if status=='unknown':return unknown('SAT 未完成：'+data)
        if status=='unsat':
            return done('unique' if witnesses else 'unsat',
                        'blocked_first_solution_unsat' if witnesses else 'sat_proved_unsat')
        w=model.disconnected_colour(data,'W')
        b=model.disconnected_colour(data,'B')
        if w or b:
            if options.dual_cuts:model.cut_dual(data)
            continue
        if not gg.validate(data):
            raise RuntimeError('SAT returned an invalid witness')
        count=len(witnesses)
        add(data,'sat_search')
        if len(witnesses)==count:raise RuntimeError('blocked solution unexpectedly repeated')
        if len(witnesses)==2:return done('multiple','two_valid_witnesses')
        local()
        if len(witnesses)==2:return done('multiple','two_valid_witnesses')
        model.block(witnesses[0])
