"""CaDiCaL browser adapter for the same uniqueness search and connectivity cuts."""
from gate_engine import Model as Z3Model


class CNF:
    def __init__(self, num_cells, backend):
        self.vars=num_cells
        self.backend=backend

    @staticmethod
    def Or(*args):
        return args

    def add(self, a):
        if isinstance(a,int):a=(a,)
        # JSON is a small, explicit boundary instead of leaving PyProxy objects
        # for JavaScript to dispose after every clause.
        self.backend.add(','.join(map(str,a)))

    def fresh(self):
        self.vars+=1
        return self.vars

    def xor(self, a,b):
        t=self.fresh()
        self.add((-t,a,b));self.add((-t,-a,-b))
        self.add((t,-a,b));self.add((t,a,-b))
        return t

    def at_most_two(self, lits):
        # Prefix sequential counter. p[i] means at least i+1 selected.
        prev=[]
        for x in lits:
            if len(prev)==2:self.add((-x,-prev[1]))
            cur=[self.fresh() for _ in range(min(2,len(prev)+1))]
            self.add((-x,cur[0]))
            for i,p in enumerate(prev):self.add((-p,cur[i]))
            if prev:self.add((-x,-prev[0],cur[1]))
            prev=cur


class BrowserModel(Z3Model):
    """Share the native solver's blocking clauses and both families of lazy cuts."""
    def __init__(self,geom,dual, factory=None):
        if factory is None:
            from js import yinyangCreateSAT
            factory=yinyangCreateSAT
        self.backend=factory()
        self.z=self.s=CNF(geom.N,self.backend)
        self.g=geom
        self.x=list(range(1,geom.N+1))
        self.nx=[-k for k in self.x]
        self.diff={}
        self.use_dual=dual
        self.color_cuts=self.dual_cuts=0
        self.cut_keys=set()
        for i,b in enumerate(geom.givens):
            if b!='.':self.s.add(self.lit(i,b))
        for quad in geom.blocks:
            for m in (0,15,6,9):
                self.s.add(tuple(self.nx[u] if m>>j&1 else self.x[u] for j,u in enumerate(quad)))
        self.s.at_most_two(self.edge(u,geom.rim[(i+1)%len(geom.rim)]) for i,u in enumerate(geom.rim))

    def edge(self,u,v):
        k=min(u,v),max(u,v)
        if k not in self.diff:self.diff[k]=self.s.xor(self.x[u],self.x[v])
        return self.diff[k]

    def one_check(self,seconds):
        ans=self.backend.check(max(0,seconds*1000), self.g.N)
        if ans=='unsat':return ('unsat',None)
        if ans=='unknown':return ('unknown','timeout')
        if len(ans)!=self.g.N or set(ans)-{'B','W'}:raise RuntimeError('invalid SAT model response')
        return ('sat',ans)
