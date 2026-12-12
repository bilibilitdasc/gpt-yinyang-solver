"""Deterministic boundary-domain projection, with no trial."""
from contradiction import Contradiction
from solve_yinyang import Solver,XorDSU
from itertools import product
from functools import lru_cache
from collections import Counter
from pathlib import Path
import argparse,json,time
VALID=[p for p in product(range(2),repeat=4) if p[0]!=p[3] or p[1]!=p[2]]
@lru_cache(None)
def window_masks(h,w):
    valid=set(VALID)
    def good(a,b):
        return all((a>>i&1,a>>(i+1)&1,b>>i&1,b>>(i+1)&1) in valid for i in range(w-1))
    trans=[[b for b in range(1<<w) if good(a,b)] for a in range(1<<w)]
    vals=[]
    def dfs(i,a,v):
        if i==h:vals.append(v);return
        for b in trans[a]:dfs(i+1,b,v|(b<<(i*w)))
    for a in range(1<<w):dfs(1,a,a)
    # Bitset of locally admissible assignments. No board-level trial.
    count=len(vals); masks=[]
    for i in range(h*w):
        buf=bytearray((count+7)//8)
        for j,v in enumerate(vals):
            if v>>i&1:buf[j//8]|=1<<(j%8)
        masks.append(int.from_bytes(buf,'little'))
    return (1<<count)-1,masks

class Improved(Solver):
    def __init__(self,rows,patterns):
        super().__init__(rows,patterns)
        self.extra={}
        self.use_windows=False;self.use_cuts=False
        self.bpos={u:k for k,u in enumerate(self.boundary)}
        self.blocks=[(r*self.m+c,r*self.m+c+1,(r+1)*self.m+c,(r+1)*self.m+c+1) for r in range(self.n-1) for c in range(self.m-1)]
        self.rim=[b for b in self.blocks if any(u in self.bpos for u in b)]
    def dsu(self):
        d=XorDSU(self.N+1)
        for u,c in enumerate(self.cells):
            if c>=0:d.union(u,self.N,c)
        for e,s in enumerate(self.edge_state):
            if s>=0:d.union(*self.edges[e][:2],s)
        for (u,v),s in self.extra.items():d.union(u,v,s)
        return d
    def allowed(self,b,d):
        roots=[d.find(u) for u in b]; ar,az=d.find(self.N)
        return [p for p in VALID if all((a!=ar or p[i]==(x^az)) and all(a!=q or p[i]^p[j]==x^y for j,(q,y) in enumerate(roots[:i])) for i,(a,x) in enumerate(roots))]
    def pair(self,u,v,w,d,reason):
        a,x=d.find(u);b,y=d.find(v)
        if a==b:
            if x^y!=w: raise Contradiction(("parity conflict",u,v,w))
            return
        d.union(u,v,w);key=tuple(sorted((u,v)));self.extra[key]=w
        self.log.append({'kind':'pair','cells':list(key),'different':w,'phase':self.phase,**reason})
    def propagate(self,d,reason):
        ar,az=d.find(self.N)
        for u in range(self.N):
            a,x=d.find(u)
            if a==ar:self.cell(u,x^az,reason)
        for e,(u,v,*_) in enumerate(self.edges):
            a,x=d.find(u);b,y=d.find(v)
            if a==b:self.edge(e,x^y,reason)
    def relations(self):
        d=self.dsu()
        for b in self.blocks:
            allowed=self.allowed(b,d)
            if not allowed: raise Contradiction(("no local completion",b))
            reason={'rule':'local_2x2_relation','block':list(b)}
            for i,u in enumerate(b):
                if all(p[i]==allowed[0][i] for p in allowed):
                    d.union(u,self.N,allowed[0][i]);self.cell(u,allowed[0][i],reason)
                for j,v in enumerate(b[:i]):
                    w=allowed[0][i]^allowed[0][j]
                    if all(p[i]^p[j]==w for p in allowed):self.pair(u,v,w,d,reason)
        self.propagate(d,{'rule':'colour_relations'})
    def boundary_rule(self):
        super().boundary_rule()
        d=self.dsu();groups={};tests=[]
        for k,u in enumerate(self.boundary):
            a,x=d.find(u)
            if a in groups:
                j,y=groups[a];tests.append(((1<<k)|(1<<j),x^y))
            else:groups[a]=(k,x)
        old=len(self.boundary_models)
        for mask,w in tests:
            self.boundary_models=[(b,s) for b,s in self.boundary_models if ((b&mask).bit_count()&1)==w]
        constraints=[]
        for block in self.rim:
            positions=[(i,self.bpos[u]) for i,u in enumerate(block) if u in self.bpos]
            mask=sum(1<<k for i,k in positions)
            allowed=self.allowed(block,d)
            if not allowed: raise Contradiction(("no local completion",block))
            values={sum(p[i]<<k for i,k in positions) for p in allowed}
            if len(values)<1<<len(positions):
                constraints.append({'block':list(block),'mask':mask,'values':sorted(values)})
                self.boundary_models=[(b,s) for b,s in self.boundary_models if b&mask in values]
        if not self.boundary_models: raise Contradiction('no legal boundary')
        allbits=(1<<len(self.boundary))-1;must=ms=allbits;may=ys=0
        for b,s in self.boundary_models:must&=b;may|=b;ms&=s;ys|=s
        reason={'rule':'boundary_interval_projection','models_before':old,'models_after':len(self.boundary_models),'constraints':len(constraints)}
        if old!=len(self.boundary_models):self.log.append({'kind':'domain','phase':self.phase,**reason,'projections':constraints,'pair_constraints':tests})
        for k,u in enumerate(self.boundary):
            if must>>k&1:self.cell(u,1,reason)
            elif not(may>>k&1):self.cell(u,0,reason)
            if ms>>k&1:self.edge(self.boundary_edges[k],1,reason)
            elif not(ys>>k&1):self.edge(self.boundary_edges[k],0,reason)
        # Propagate the filtered boundary domain back into each rim square.
        d=self.dsu()
        for block in self.rim:
            positions=[(i,self.bpos[u]) for i,u in enumerate(block) if u in self.bpos]
            mask=sum(1<<k for i,k in positions)
            vals={b&mask for b,_ in self.boundary_models}
            allowed=[p for p in self.allowed(block,d) if sum(p[i]<<k for i,k in positions) in vals]
            if not allowed: raise Contradiction(("no local completion",block))
            reason={'rule':'boundary_rim_feedback','block':list(block),'remaining_boundary_patterns':len(self.boundary_models)}
            for i,u in enumerate(block):
                if all(p[i]==allowed[0][i] for p in allowed):
                    d.union(u,self.N,allowed[0][i]);self.cell(u,allowed[0][i],reason)
                for j,v in enumerate(block[:i]):
                    w=allowed[0][i]^allowed[0][j]
                    if all(p[i]^p[j]==w for p in allowed):self.pair(u,v,w,d,reason)
        # Equal/complementary columns of the boundary domain are relations.
        signatures={};full=(1<<len(self.boundary_models))-1
        for k,u in enumerate(self.boundary):
            if self.cells[u]>=0:continue
            sig=sum(((b>>k)&1)<<i for i,(b,_) in enumerate(self.boundary_models))
            if sig in signatures:self.pair(u,signatures[sig],0,d,{'rule':'boundary_domain_relation'})
            elif full^sig in signatures:self.pair(u,signatures[full^sig],1,d,{'rule':'boundary_domain_relation'})
            else:signatures[sig]=u
        self.propagate(d,{'rule':'boundary_relation'})

    def connectivity(self):
        # A same-colour path cannot cross a known interface edge, even if
        # the endpoint colours themselves are unknown.
        d=self.dsu();ar,az=d.find(self.N)
        for colour in (0,1):
            marked=[u for u,c in enumerate(self.cells) if c==colour]
            if not marked:continue
            root=marked[0];disc=[-1]*self.N;low=[0]*self.N;sub=[0]*self.N;mandatory=set();tick=0
            def dfs(u,parent):
                nonlocal tick
                disc[u]=low[u]=tick;tick+=1;sub[u]=int(self.cells[u]==colour)
                for v,e in self.cell_edges[u]:
                    if self.cells[v]==1-colour or self.edge_state[e]==1:continue
                    a,x=d.find(u);b,y=d.find(v)
                    if a==b and x!=y:continue
                    if disc[v]<0:
                        dfs(v,u);sub[u]+=sub[v];low[u]=min(low[u],low[v])
                        if self.cells[u]<0 and low[v]>=disc[u] and sub[v]>0:mandatory.add(u)
                    elif v!=parent:low[u]=min(low[u],disc[v])
            dfs(root,-1)
            if not all(disc[u]>=0 for u in marked): raise Contradiction("disconnected known colour")
            for u,c in enumerate(self.cells):
                if c<0 and disc[u]<0:self.cell(u,1-colour,{'rule':'interface_aware_unreachable','excluded_colour':colour})
            for u in sorted(mandatory):self.cell(u,colour,{'rule':'interface_aware_articulation'})

    def windows(self):
        d=self.dsu()
        for h,w in [(3,3),(3,4),(4,3),(4,4)]:
            if h>self.n or w>self.m:continue
            full,ms=window_masks(h,w)
            for r in range(self.n-h+1):
                for c in range(self.m-w+1):
                    b=[(r+i)*self.m+c+j for i in range(h) for j in range(w)]
                    ar,az=d.find(self.N);roots=[d.find(u) for u in b]
                    if all(a==ar for a,x in roots):continue
                    poss=full; reps={}
                    for i,(a,x) in enumerate(roots):
                        if a==ar:poss&=ms[i] if x^az else full^ms[i]
                        elif a in reps:
                            j,y=reps[a];mask=ms[i]^ms[j];poss&=mask if x^y else full^mask
                        else:reps[a]=(i,x)
                    if not poss: raise Contradiction(("no local completion",r,c,h,w))
                    reason={'rule':'local_window','window':[r+1,c+1,h,w]}
                    for i,x in reps.values():
                        z=1 if poss&ms[i]==poss else 0 if not poss&ms[i] else -1
                        if z>=0:d.union(b[i],self.N,z);self.cell(b[i],z,reason)
                    for i,x in reps.values():
                        for j,y in reps.values():
                            if i<=j:continue
                            mask=ms[i]^ms[j];z=1 if poss&mask==poss else 0 if not poss&mask else -1
                            if z>=0:self.pair(b[i],b[j],z,d,reason)
        self.propagate(d,{'rule':'window_relation'})

    def dual_cuts(self):
        # In the graph of still-possible interface edges, a bridge cannot
        # appear in a cycle. A two-edge cut separating required interior
        # vertices forces both edges. Tarjan on each edge-deleted graph.
        adj=[[] for _ in range(self.V)]
        for e,s in enumerate(self.edge_state):
            if s==0:continue
            a,b=self.edges[e][2:];adj[a].append((b,e));adj[b].append((a,e))
        def bridges(skip):
            disc=[-1]*self.V;low=[0]*self.V;sub=[0]*self.V;tick=0;result=[]
            def dfs(u,pe):
                nonlocal tick
                disc[u]=low[u]=tick;tick+=1;sub[u]=int(u!=self.out)
                for v,e in adj[u]:
                    if e==pe or e==skip:continue
                    if disc[v]<0:
                        dfs(v,e);sub[u]+=sub[v];low[u]=min(low[u],low[v])
                        if low[v]>disc[u]:result.append((e,sub[v]))
                    else:low[u]=min(low[u],disc[v])
            dfs(0,-1)
            if sub[0]!=self.out: raise Contradiction('possible interface disconnected')
            return result
        bs=bridges(-1)
        for e,_ in bs:
            if self.edge(e,0,{'rule':'interface_bridge'}):return
        if bs:return
        # It suffices to remove each unknown edge. The cut partner may be fixed.
        for e,s in enumerate(self.edge_state):
            if s!=-1:continue
            for f,inside in bridges(e):
                if 0<inside<self.out:
                    reason={'rule':'interface_two_edge_cut','cut':[e,f]}
                    self.edge(e,1,reason);self.edge(f,1,reason);return

    def rectangle_balance(self):
        # On a rectangle of dual vertices, sum degree * checkerboard sign.
        # Internal edges cancel. Only the signed boundary edges remain.
        H,W=self.n-1,self.m-1
        top=[];bottom=[];left=[];right=[]
        def eid(u,v):return self.by_pair[tuple(sorted((u,v)))]
        for r in range(H):
            top.append([eid(r*self.m+c,r*self.m+c+1) for c in range(W)])
            bottom.append([eid((r+1)*self.m+c,(r+1)*self.m+c+1) for c in range(W)])
        for c in range(W):
            left.append([eid(r*self.m+c,(r+1)*self.m+c) for r in range(H)])
            right.append([eid(r*self.m+c+1,(r+1)*self.m+c+1) for r in range(H)])
        def prefix(lines,transpose=False):
            result=[]
            for i,line in enumerate(lines):
                lo=[0];hi=[0]
                for j,e in enumerate(line):
                    sign=1 if (i+j)%2==0 else -1;s=self.edge_state[e]
                    lo.append(lo[-1]+(sign if s==1 else min(0,sign) if s<0 else 0))
                    hi.append(hi[-1]+(sign if s==1 else max(0,sign) if s<0 else 0))
                result.append((lo,hi))
            return result
        T,B,L,R=map(prefix,(top,bottom,left,right))
        for a in range(H):
            for b in range(a,H):
                tl,th=T[a];bl,bh=B[b]
                for c in range(W):
                    ll,lh=L[c];xl=ll[b+1]-ll[a];xh=lh[b+1]-lh[a]
                    for d in range(c,W):
                        rl,rh=R[d];lo=tl[d+1]-tl[c]+bl[d+1]-bl[c]+xl+rl[b+1]-rl[a];hi=th[d+1]-th[c]+bh[d+1]-bh[c]+xh+rh[b+1]-rh[a]
                        target=0 if (b-a+1)*(d-c+1)%2==0 else (2 if (a+c)%2==0 else -2)
                        if not lo<=target<=hi: raise Contradiction(('rectangle balance',a,b,c,d))
                        if lo==hi or target not in (lo,hi):continue
                        reason={'rule':'interface_rectangle_balance','rectangle':[a+1,c+1,b+1,d+1],'target':target,'range':[lo,hi]}
                        for i,j,e in [(a,j,top[a][j]) for j in range(c,d+1)]+[(b,j,bottom[b][j]) for j in range(c,d+1)]+[(i,c,left[c][i]) for i in range(a,b+1)]+[(i,d,right[d][i]) for i in range(a,b+1)]:
                            if self.edge_state[e]<0:
                                s=int(((i+j)%2==0)==(target==hi));self.edge(e,s,reason)
                        return
        
    def local_regions(self):
        # Generate local patterns on demand for dense windows. Only bounded
        # regions are examined; no full-board candidate is searched.
        d=self.dsu()
        for h,w in [(4,4),(5,5),(6,6)]:
            if h>self.n or w>self.m:continue
            blocks=[(i*w+j,i*w+j+1,(i+1)*w+j,(i+1)*w+j+1) for i in range(h-1) for j in range(w-1)]
            adj=[[a*w+b for a,b in ((i-1,j),(i+1,j),(i,j-1),(i,j+1)) if 0<=a<h and 0<=b<w] for i in range(h) for j in range(w)]
            for r in range(self.n-h+1):
                for c in range(self.m-w+1):
                    cells=[(r+i)*self.m+c+j for i in range(h) for j in range(w)]
                    if not any(self.cells[u]<0 for u in cells):continue
                    ar,az=d.find(self.N);roots=[d.find(u) for u in cells];ids={a:i for i,a in enumerate(dict.fromkeys(a for a,x in roots if a!=ar))}
                    if not ids or len(ids)>9:continue
                    cellset=set(cells);exterior=[any(v==k and u not in cellset for u,v in enumerate(self.cells)) for k in (0,1)]
                    exits={i for i,u in enumerate(cells) if any(v not in cellset for v in self.neighbours[u])}
                    config=[]
                    for bits in range(1<<len(ids)):
                        p=[x^az if a==ar else x^(bits>>ids[a]&1) for a,x in roots]
                        if any(p[a]==p[e] and p[b]==p[f] for a,b,f,e in blocks):continue
                        seen=set();ok=True
                        for u,k in enumerate(p):
                            if u in seen:continue
                            q=[u];seen.add(u);esc=False
                            for v in q:
                                esc|=v in exits
                                for t in adj[v]:
                                    if t not in seen and p[t]==k:seen.add(t);q.append(t)
                            if not esc and (exterior[k] or len(q)!=p.count(k)):ok=False;break
                        if ok:config.append(bits)
                    if not config: raise Contradiction(("no local completion",r,c,h,w))
                    reason={'rule':'local_region_patterns','window':[r+1,c+1,h,w],'variables':len(ids),'patterns':len(config)}
                    reps={a:i for i,(a,x) in enumerate(roots) if a!=ar}
                    for a,i in reps.items():
                        k=ids[a];v=(config[0]>>k&1)^roots[i][1]
                        if all((z>>k&1)^roots[i][1]==v for z in config):d.union(cells[i],self.N,v);self.cell(cells[i],v,reason)
                        for b,j in reps.items():
                            if j>=i:continue
                            l=ids[b];v=((config[0]>>k^config[0]>>l)&1)^roots[i][1]^roots[j][1]
                            if all(((z>>k^z>>l)&1)^roots[i][1]^roots[j][1]==v for z in config):self.pair(cells[i],cells[j],v,d,reason)
        self.propagate(d,{'rule':'local_region_relation'})

    def solve(self):
        methods=[self.relations,self.degree,self.avoid_loops,self.boundary_rule,self.connectivity]
        i=0
        while True:
            i+=1;start=len(self.log);before=self.cells.count(-1)
            for method in methods:
                self.phase=f'round_{i}:{method.__name__}';method()
            if len(self.log)==start and self.variants!=[[],[]]:
                self.phase=f'round_{i}:patterns';self.patterns()
            if len(self.log)==start and self.use_cuts:
                self.phase=f'round_{i}:dual_cuts';self.dual_cuts()
            if len(self.log)==start and self.use_cuts:
                self.phase=f'round_{i}:rectangle_balance';self.rectangle_balance()
            if len(self.log)==start and self.use_windows:
                self.phase=f'round_{i}:windows';self.windows()
            if len(self.log)==start and self.use_windows:
                self.phase=f'round_{i}:local_regions';self.local_regions()
            after=self.cells.count(-1)
            self.rounds.append({'round':i,'unknown_cells':after,'new_facts':len(self.log)-start,'boundary_patterns':len(self.boundary_models)})
            if len(self.log)==start or after==0:break
        self.verify();return self.cells.count(-1)==0

def main():
    p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('--windows',action='store_true');p.add_argument('--cuts',action='store_true');p.add_argument('--advanced',action='store_true',help='enable both advanced rule families');p.add_argument('--max-clues',type=int,default=6);p.add_argument('--out',default='result');p.add_argument('--patterns',default=str(Path(__file__).with_name('patterns.json')));args=p.parse_args()
    lines=Path(args.input).read_text().splitlines();n,m=map(int,lines[0].split());rows=lines[1:];assert len(rows)==n and all(len(r)==m for r in rows)
    pats=[b for b in json.loads(Path(args.patterns).read_text())['boards'] if len(b['clues'])<=args.max_clues]
    t=time.monotonic();s=Improved(rows,pats);s.use_windows=args.windows or args.advanced;s.use_cuts=args.cuts or args.advanced;s.solve();out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    result=[''.join('.WB'[v+1] for v in s.cells[r*m:(r+1)*m]) for r in range(n)]
    summary={'solved':-1 not in s.cells,'unknown':s.cells.count(-1),'initial_unknown':s.initial.count(-1),'max_clues':args.max_clues,'windows':s.use_windows,'cuts':s.use_cuts,'seconds':time.monotonic()-t,'rules':dict(Counter(e['rule'] for e in s.log if e['kind']=='cell')),'rounds':s.rounds}
    (out/'result.txt').write_text(lines[0]+'\n'+'\n'.join(result)+'\n');(out/'log.json').write_text(json.dumps(s.log));(out/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps({k:v for k,v in summary.items() if k!='rounds'}),flush=True)
if __name__=='__main__':main()
