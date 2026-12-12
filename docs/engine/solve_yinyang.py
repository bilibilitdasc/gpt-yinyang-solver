"""Deterministic Yin-Yang propagation; no SAT, no guessed-cell branches.

The interface is a Hamiltonian cycle on the internal dual grid, optionally
including the outside vertex when the number of internal vertices is even. Each outside edge is a
boundary colour switch. Local degree, parity and premature-loop constraints
are propagated together with colour connectivity and the supplied patterns.
"""
from contradiction import Contradiction
import argparse,json,sys
from pathlib import Path
from collections import deque,Counter
from itertools import product
sys.setrecursionlimit(100000)

class DSU:
    def __init__(self,n):self.p=list(range(n));self.size=[1]*n
    def find(self,x):
        while x!=self.p[x]:self.p[x]=self.p[self.p[x]];x=self.p[x]
        return x
    def union(self,x,y):
        x=self.find(x);y=self.find(y)
        if x==y:return False
        if self.size[x]<self.size[y]:x,y=y,x
        self.p[y]=x;self.size[x]+=self.size[y];return True

class XorDSU:
    def __init__(self,n):self.p=list(range(n));self.size=[1]*n;self.x=[0]*n
    def find(self,u):
        if self.p[u]!=u:
            parent=self.p[u];root,parity=self.find(parent)
            self.p[u]=root;self.x[u]^=parity
        return self.p[u],self.x[u]
    def union(self,u,v,w):
        a,x=self.find(u);b,y=self.find(v)
        if a==b:
            if x^y!=w: raise Contradiction(('inconsistent same/different colour relation',u,v,w))
            return
        if self.size[a]<self.size[b]:a,b=b,a
        self.p[b]=a;self.x[b]=x^y^w;self.size[a]+=self.size[b]

class Solver:
    def __init__(self,rows,patterns):
        self.n=len(rows);self.m=len(rows[0]);self.N=self.n*self.m
        assert self.n>=2 and self.m>=2 and all(len(row)==self.m for row in rows), 'rectangular board with at least two rows and columns required'
        self.out_optional=((self.n-1)*(self.m-1)%2==0)
        self.initial=[{'W':0,'B':1,'.':-1}[c]for row in rows for c in row]
        self.cells=self.initial[:];self.log=[];self.rounds=[];self.phase='initial'
        self.out=(self.n-1)*(self.m-1);self.V=self.out+1
        self.dual=[[]for _ in range(self.V)];self.edges=[];self.edge_state=[];self.cell_edges=[[]for _ in range(self.N)];self.by_pair={}
        def add(u,v,a,b):
            e=len(self.edges);self.edges.append((u,v,a,b));self.edge_state.append(-1)
            self.dual[a].append(e);self.dual[b].append(e);self.cell_edges[u].append((v,e));self.cell_edges[v].append((u,e));self.by_pair[min(u,v),max(u,v)]=e
        def node(i,j):return i*(self.m-1)+j
        for i in range(self.n):
            for j in range(self.m-1):
                add(i*self.m+j,i*self.m+j+1,self.out if i==0 else node(i-1,j),self.out if i==self.n-1 else node(i,j))
        for i in range(self.n-1):
            for j in range(self.m):
                add(i*self.m+j,(i+1)*self.m+j,self.out if j==0 else node(i,j-1),self.out if j==self.m-1 else node(i,j))
        self.neighbours=[[v for v,e in a]for a in self.cell_edges]
        self.boundary=[j for j in range(self.m)]+[i*self.m+self.m-1 for i in range(1,self.n)]+[(self.n-1)*self.m+j for j in range(self.m-2,-1,-1)]+[i*self.m for i in range(self.n-2,0,-1)]
        L=len(self.boundary);self.boundary_edges=[];allowed=[]
        for k,u in enumerate(self.boundary):
            v=self.boundary[(k+1)%L];e=self.by_pair[min(u,v),max(u,v)];self.boundary_edges.append(e)
            a,b=self.edges[e][2:];inside=b if a==self.out else a
            r,c=divmod(inside,self.m-1)
            if not self.out_optional and (r+c)%2:
                self.edge(e,0,{'rule':'boundary_parity','detail':'even x even: boundary switch attachment must have even checkerboard parity'})
            else:allowed.append(k)
        self.boundary_models=[];all_bits=(1<<L)-1
        if self.out_optional: self.boundary_models.extend([(0,0),(all_bits,0)])
        for at,i in enumerate(allowed):
            for j in allowed[at+1:]:
                if self.out_optional:
                    def par(k):
                        a,b=self.edges[self.boundary_edges[k]][2:];r,c=divmod(b if a==self.out else a,self.m-1);return (r+c)%2
                    if par(i)==par(j):continue
                black=((1<<(j-i))-1)<<(i+1);switch=(1<<i)|(1<<j)
                self.boundary_models.append((black,switch));self.boundary_models.append((all_bits^black,switch))
        self.variants=[[],[]];seen=set()
        for b in patterns:
            for swap,sx,sy,flip in product((False,True),(-1,1),(-1,1),(0,1)):
                def point(p):
                    x,y,c=p[:3]
                    if swap:x,y=y,x
                    return sx*x,sy*y,c^flip
                clues=sorted(point(p)for p in b['clues']);goals=sorted(point(p)for p in b['entailed']);ax,ay,ac=clues[0]
                cond=tuple((x-ax,y-ay,c)for x,y,c in clues[1:]);goals=tuple((x-ax,y-ay,c)for x,y,c in goals)
                key=(ac,cond,goals)
                if key in seen:continue
                seen.add(key);pts=[(0,0,ac)]+list(cond)+list(goals)
                bounds=(min(p[0]for p in pts),max(p[0]for p in pts),min(p[1]for p in pts),max(p[1]for p in pts))
                self.variants[ac].append((cond,goals,bounds,b['id'],b['simple']))

    def cell(self,u,c,reason):
        if self.cells[u]>=0:
            assert self.cells[u]==c,('cell contradiction',divmod(u,self.m),c,reason)
            return False
        self.cells[u]=c;self.log.append({'kind':'cell','row':u//self.m+1,'col':u%self.m+1,'colour':c,'phase':self.phase,**reason});return True
    def edge(self,e,s,reason):
        if self.edge_state[e]>=0:
            assert self.edge_state[e]==s,('interface contradiction',e,s,reason)
            return False
        self.edge_state[e]=s;u,v,a,b=self.edges[e]
        self.log.append({'kind':'edge','id':e,'cells':[u,v],'different':s,'phase':self.phase,**reason});return True

    def relations(self):
        d=XorDSU(self.N+1);anchor=self.N
        for u,c in enumerate(self.cells):
            if c>=0:d.union(u,anchor,c)
        for e,s in enumerate(self.edge_state):
            if s>=0:
                u,v,a,b=self.edges[e];d.union(u,v,s)
        root,zero=d.find(anchor)
        for u in range(self.N):
            r,p=d.find(u)
            if r==root:self.cell(u,p^zero,{'rule':'colour_relations','detail':'propagate established adjacent same/different relations from a known colour'})
        for e,(u,v,a,b)in enumerate(self.edges):
            if self.edge_state[e]>=0:continue
            r,p=d.find(u);q,t=d.find(v)
            if r==q:self.edge(e,p^t,{'rule':'colour_relations','detail':'the two cells have a determined parity relation'})

    def degree(self):
        q=deque(range(self.V));queued=[True]*self.V
        while q:
            v=q.popleft();queued[v]=False;es=self.dual[v]
            if v==self.out and self.out_optional:continue
            yes=sum(self.edge_state[e]==1 for e in es);unknown=[e for e in es if self.edge_state[e]<0]
            assert yes<=2<=yes+len(unknown),('interface vertex degree impossible',v,yes,unknown)
            force=0 if yes==2 else 1 if yes+len(unknown)==2 else None
            if force is not None:
                for e in unknown:
                    self.edge(e,force,{'rule':'interface_degree','vertex':v,'detail':'every internal vertex (and the outside vertex in even x even) has interface degree two'})
                    for w in self.edges[e][2:]:
                        if not queued[w]:queued[w]=True;q.append(w)

    def avoid_loops(self):
        d=DSU(self.V)
        for e,s in enumerate(self.edge_state):
            if s==1:
                a,b=self.edges[e][2:]
                if not d.union(a,b):assert d.size[d.find(a)]==self.V or (self.out_optional and d.size[d.find(a)]==self.out and d.find(a)!=d.find(self.out)),('premature forced interface loop',e)
        for e,s in enumerate(self.edge_state):
            if s<0:
                a,b=self.edges[e][2:];r=d.find(a)
                if r==d.find(b)and d.size[r]<self.V and not (self.out_optional and d.size[r]==self.out and r!=d.find(self.out)):self.edge(e,0,{'rule':'no_premature_interface_loop','component_vertices':d.size[r],'total_vertices':self.V})

    def boundary_rule(self):
        white=black=present=absent=0
        for k,u in enumerate(self.boundary):
            c=self.cells[u]
            if c==0:white|=1<<k
            if c==1:black|=1<<k
            s=self.edge_state[self.boundary_edges[k]]
            if s==0:absent|=1<<k
            if s==1:present|=1<<k
        self.boundary_models=[(b,s)for b,s in self.boundary_models if b&white==0 and b&black==black and s&absent==0 and s&present==present]
        assert self.boundary_models,'No boundary with two contiguous colour runs and permitted parity switches'
        allbits=(1<<len(self.boundary))-1;must=must_switch=allbits;may=may_switch=0
        for b,s in self.boundary_models:must&=b;may|=b;must_switch&=s;may_switch|=s
        reason={'rule':'boundary_runs_and_parity','remaining_boundary_patterns':len(self.boundary_models)}
        for k,u in enumerate(self.boundary):
            if must>>k&1:self.cell(u,1,reason)
            elif not(may>>k&1):self.cell(u,0,reason)
            if must_switch>>k&1:self.edge(self.boundary_edges[k],1,reason)
            elif not(may_switch>>k&1):self.edge(self.boundary_edges[k],0,reason)

    def connectivity(self):
        for colour in (0,1):
            marked=[u for u,c in enumerate(self.cells)if c==colour]
            if not marked:continue
            root=marked[0];disc=[-1]*self.N;low=[0]*self.N;sub=[0]*self.N;parent=[-1]*self.N;mandatory=set();tick=0
            def dfs(u):
                nonlocal tick
                disc[u]=low[u]=tick;tick+=1;sub[u]=int(self.cells[u]==colour)
                for v in self.neighbours[u]:
                    if self.cells[v]==1-colour:continue
                    if disc[v]<0:
                        parent[v]=u;dfs(v);sub[u]+=sub[v];low[u]=min(low[u],low[v])
                        # Root is an already known colour. A marked child region
                        # separated from it forces this unknown articulation cell.
                        if self.cells[u]<0 and low[v]>=disc[u]and sub[v]>0:mandatory.add(u)
                    elif v!=parent[u]:low[u]=min(low[u],disc[v])
            dfs(root)
            assert all(disc[u]>=0 for u in marked),('known colour components cannot connect',colour)
            for u,c in enumerate(self.cells):
                if c<0 and disc[u]<0:self.cell(u,1-colour,{'rule':'unreachable_colour','excluded_colour':colour,'detail':'no path through this colour or unknown cells to any known cell of that colour'})
            for u in sorted(mandatory):self.cell(u,colour,{'rule':'colour_connectivity_articulation','detail':'this cell is the only connection between regions containing known cells of the same colour'})

    def patterns(self):
        counts=Counter(self.cells)
        for u in range(self.N):
            colour=self.cells[u]
            if colour<0:continue
            r,c=divmod(u,self.m)
            for cond,goals,(lo,hi,left,right),pid,simple in self.variants[colour]:
                if r+lo<0 or r+hi>=self.n or c+left<0 or c+right>=self.m:continue
                if not all(self.cells[(r+x)*self.m+c+y]==v for x,y,v in cond):continue
                if not simple:
                    area=(hi-lo+1)*(right-left+1)
                    if any(counts[k]<=area for k in (0,1)):
                        inside=Counter(self.cells[i*self.m+j]for i in range(r+lo,r+hi+1)for j in range(c+left,c+right+1))
                        if any(counts[k]<=inside[k]for k in (0,1)):continue
                premises=[[r+1,c+1,colour]]+[[r+x+1,c+y+1,v]for x,y,v in cond]
                for x,y,v in goals:self.cell((r+x)*self.m+c+y,v,{'rule':'catalogue_pattern','pattern':pid,'premises':premises})

    def solve(self):
        methods=[self.relations,self.degree,self.avoid_loops,self.boundary_rule,self.connectivity,self.patterns]
        for iteration in range(1,self.N+len(self.edges)+2):
            start=len(self.log);before=self.cells.count(-1)
            for method in methods:
                self.phase=f'round_{iteration}:{method.__name__}';method()
            after=self.cells.count(-1);row={'round':iteration,'new_cells':before-after,'unknown_cells':after,'new_facts':len(self.log)-start,'boundary_patterns':len(self.boundary_models)}
            self.rounds.append(row);print(json.dumps(row),flush=True)
            if len(self.log)==start:break
        else:raise RuntimeError('monotone iteration bound exceeded')
        self.verify();return self.cells.count(-1)==0

    def verify(self):
        assert all(a<0 or a==b for a,b in zip(self.initial,self.cells))
        for r in range(self.n-1):
            for c in range(self.m-1):
                p=[self.cells[r*self.m+c],self.cells[r*self.m+c+1],self.cells[(r+1)*self.m+c],self.cells[(r+1)*self.m+c+1]]
                if -1 not in p:assert len(set(p))>1 and not(p[0]==p[3]!=p[1]==p[2])
        if -1 not in self.cells:
            for colour in (0,1):
                target={u for u,c in enumerate(self.cells)if c==colour};seen={next(iter(target))};q=list(seen)
                for u in q:
                    for v in self.neighbours[u]:
                        if v in target and v not in seen:seen.add(v);q.append(v)
                assert seen==target
            for e,(u,v,a,b)in enumerate(self.edges):
                if self.edge_state[e]>=0:assert self.edge_state[e]==self.cells[u]^self.cells[v]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--input',required=True);ap.add_argument('--patterns',required=True);ap.add_argument('--out',required=True);args=ap.parse_args()
    ls=Path(args.input).read_text().splitlines();n,m=map(int,ls[0].split());rows=ls[1:]
    assert len(rows)==n and all(len(s)==m for s in rows)
    doc=json.loads(Path(args.patterns).read_text());patterns=doc['boards']
    solver=Solver(rows,patterns);solved=solver.solve();out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    result=[''.join('.'if x<0 else'W'if x==0 else'B'for x in solver.cells[r*m:(r+1)*m])for r in range(n)]
    (out/'result.txt').write_text(f'{n} {m}\n'+'\n'.join(result)+'\n')
    rules=Counter(e['rule']for e in solver.log if e['kind']=='cell')
    summary={'solved':solved,'rows':n,'cols':m,'initial_givens':sum(x>=0 for x in solver.initial),'deduced_cells':sum(a<0<=b for a,b in zip(solver.initial,solver.cells)),
             'unknown_cells':solver.cells.count(-1),'black':solver.cells.count(1),'white':solver.cells.count(0),'rounds':solver.rounds,'cell_deductions_by_rule':dict(rules),
             'method':'Deterministic propagation only; no SAT, no guessed-cell branches. Boundary propagation checks only legal two-run/parity boundary templates.'}
    (out/'result.json').write_text(json.dumps({'summary':summary,'grid':result,'initial_grid':rows,'unresolved':[[u//m+1,u%m+1]for u,c in enumerate(solver.cells)if c<0]},ensure_ascii=False,indent=2))
    (out/'deductions.json').write_text(json.dumps(solver.log,ensure_ascii=False,indent=2))
    print('FINAL',json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
