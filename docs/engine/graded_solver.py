"""Human-facing rule isolation. Technical levels are not calibrated human ratings."""
from __future__ import annotations
from contradiction import Contradiction
import argparse,json,time
from pathlib import Path
from collections import Counter,deque
import legacy_graded_solver as legacy
from legacy_graded_solver import load_puzzle
from solver import VALID
from solve_yinyang import XorDSU

LEVEL_NAMES={1:'直接2×2、单出口与仅依赖棋子颜色的连通性',2:'整盘边界推理（仅使用棋子颜色）',3:'4～5子定式',4:'6子定式',5:'局部窗口枚举',6:'出口连通性定式与同异色关系',7:'界面闭环及高级界面推理'}
legacy.LEVEL_NAMES.setdefault(7,'高级界面推理')

class GradedSolver(legacy.GradedSolver):
    def __init__(self,rows,patterns,max_level=7,max_clues=6):
        super().__init__(rows,patterns,max_level,max_clues)
        # The legacy constructor silently installed even-board parity edges.
        # Keep only adjacent relations already justified by coloured givens.
        self._all_boundary_models=list(self.boundary_models)
        self.edge_state=[-1]*len(self.edges)
        self.log=[];self.cell_source={};self.edge_source={};self.pair_source={}
        self.sync_edges()

    def sources(self,reason):
        cells=[];edges=[];pairs=[]
        rule=reason.get('rule','')
        if 'premises'in reason:cells +=[(r-1)*self.m+c-1 for r,c,v in reason['premises']]
        cells +=reason.get('known_premises',[])
        if rule in ('known_component_single_exit','exit_connectivity_pattern'):
            comp=reason.get('component',[]);cells+=comp
            cells +=[v for u in comp for v in self.neighbours[u]if self.cells[v]>=0]
            edges +=[e for u in comp for v,e in self.cell_edges[u]]
        for key in ('outside_same_colour','inside_same_colour','anchor'):
            if reason.get(key)is not None:cells.append(reason[key])
        edges +=reason.get('path_edges',[])
        edges +=reason.get('relation_edges',[])
        pairs +=[tuple(x)for x in reason.get('relation_pairs',[])]
        if 'edge'in reason:edges.append(reason['edge'])
        if 'block'in reason:
            cells+=list(reason['block'])
            if rule=='relation_2x2':
                bb=set(reason['block']);edges +=[e for e,(u,v,*_)in enumerate(self.edges)if u in bb and v in bb]
                pairs +=[p for p in self.extra if p[0]in bb and p[1]in bb]
                d=self.dsu();unknown=[u for u in bb if self.cells[u]<0]
                for i,u in enumerate(unknown):
                    for v in unknown[:i]:
                        if d.find(u)[0]!=d.find(v)[0]:continue
                        for a,b,ref in self.relation_path(u,v):
                            if ref[0]=='edge':edges.append(ref[1])
                            else:pairs.append(ref[1])
        if 'window'in reason:
            r,c,h,w=reason['window'];r-=1;c-=1
            cells +=[(r+i)*self.m+c+j for i in range(h)for j in range(w)]
            if rule=='relation_window':
                block=[(r+i)*self.m+c+j for i in range(h)for j in range(w)]
                for i,j,z in reason.get('relations',[]):
                    for a,b,ref in self.relation_path(block[i],block[j]):
                        if ref[0]=='edge':edges.append(ref[1])
                        else:pairs.append(ref[1])
            for colour in (0,1):
                outside=next((u for u,x in enumerate(self.cells)if x==colour and not(r<=u//self.m<r+h and c<=u%self.m<c+w)),None)
                if outside is not None:cells.append(outside)
        if not(cells or edges or pairs):
            # A conservative dependency list is preferable to a missing cause.
            cells=[u for u,x in enumerate(self.cells)if x>=0]
            if self.current_tier>=6:
                edges +=list(self.edge_source);pairs +=list(self.pair_source)
        deps={self.cell_source[u]for u in cells if u in self.cell_source}
        deps.update(self.edge_source[e]for e in edges if e in self.edge_source)
        deps.update(self.pair_source[p]for p in pairs if p in self.pair_source)
        return sorted(deps)

    def annotate(self,start,deps):
        for i in range(start,len(self.log)):
            self.log[i]['fact_id']=i
            self.log[i]['tier_name']=LEVEL_NAMES[self.log[i]['tier']]
            self.log[i]['depends_on']=[j for j in deps if j<i]

    def cell(self,u,colour,reason):
        if self.cells[u]>=0:return super().cell(u,colour,reason)
        deps=self.sources(reason);old=len(self.log);answer=super().cell(u,colour,reason)
        self.annotate(old,deps)
        if answer:self.cell_source[u]=old
        return answer

    def edge(self,e,different,reason):
        if not hasattr(self,'cell_source'):return super().edge(e,different,reason)
        deps=self.sources(reason);old=len(self.log);answer=super().edge(e,different,reason)
        self.annotate(old,deps)
        if len(self.log)>old:self.edge_source[e]=old
        return answer

    def pair(self,u,v,different,d,reason):
        deps=self.sources(reason);old=len(self.log);answer=super().pair(u,v,different,d,reason)
        self.annotate(old,deps)
        if len(self.log)>old:self.pair_source[tuple(sorted((u,v)))]=old
        return answer

    def record_application(self,level,old):
        super().record_application(level,old)
        for e in self.log[old:]:
            e['effective_level']=max([e['tier']]+[self.log[i].get('effective_level',self.log[i]['tier'])for i in e['depends_on']])
        for app in self.applications:
            if app['id']>=self.log[old]['application']:
                app['effective_level']=max(e['effective_level']for e in self.log[old:]if e['application']==app['id'])

    def basic_allowed(self,b):
        # No stored abstract relations are allowed to make a level-1 deduction.
        return [p for p in VALID if all(self.cells[u]<0 or self.cells[u]==p[i]for i,u in enumerate(b))]

    def basic_2x2(self):
        for b in self.blocks:
            if all(self.cells[u]>=0 for u in b):continue
            ps=self.basic_allowed(b)
            known=[u for u in b if self.cells[u]>=0]
            reason={'rule':'basic_2x2','block':list(b),'known_premises':known,
                    'basis':'no_monochrome'if len({self.cells[u]for u in known})==1 else'no_checkerboard'}
            if self.forced_cells(b,ps,reason):return True
        return False

    def single_exit(self):
        seen=set();totals=Counter(self.cells)
        for start,col in enumerate(self.cells):
            if col<0 or start in seen:continue
            comp=[start];seen.add(start);exits=set()
            for u in comp:
                for v in self.neighbours[u]:
                    if self.cells[v]==col and v not in seen:comp.append(v);seen.add(v)
                    elif self.cells[v]<0:exits.add(v)
            if len(exits)!=1 or totals[col]<=len(comp):continue
            outside=next(u for u,x in enumerate(self.cells)if x==col and u not in set(comp))
            walls=sorted({v for u in comp for v in self.neighbours[u]if self.cells[v]==1-col})
            self.cell(next(iter(exits)),col,{'rule':'known_component_single_exit','component':comp,'exits':sorted(exits),'outside_same_colour':outside,'known_premises':walls})
            return True
        return False

    def simple_boundary(self):
        known=[k for k,u in enumerate(self.boundary)if self.cells[u]>=0]
        if len({self.cells[self.boundary[k]]for k in known})<2:return False
        L=len(self.boundary)
        for i,a in enumerate(known):
            b=known[(i+1)%len(known)];u=self.boundary[a];v=self.boundary[b]
            if self.cells[u]!=self.cells[v]:continue
            arc=[];j=(a+1)%L
            while j!=b:arc.append(self.boundary[j]);j=(j+1)%L
            if not arc:continue
            other=next(self.boundary[k]for k in known if self.cells[self.boundary[k]]!=self.cells[u])
            self.cell(arc[0],self.cells[u],{'rule':'boundary_same_colour_arc','arc':arc,'known_premises':[u,v,other]})
            return True
        return False

    def level1(self):
        # Return immediately after a successful rule; restart from 2x2 next.
        if self.basic_2x2():return
        if self.single_exit():return
        self.plain_connectivity()

    def replay_separation(self,colour,root,separated,seen):
        """Pick the shorter of two complete opposite-colour frontiers."""
        other={separated};q=[separated]
        for u in q:
            for v in self.neighbours[u]:
                if v not in other and self.cells[v]!=1-colour:
                    other.add(v);q.append(v)
        def frontier(group):
            return sorted({v for u in group for v in self.neighbours[u] if self.cells[v]==1-colour})
        a,b=frontier(seen),frontier(other)
        if len(b)<len(a):
            root,separated,a=separated,root,b
        return dict(code='disconnected',colour=colour,cells=[root,separated],walls=a)

    def plain_connectivity(self):
        for colour in (0,1):
            marked=[u for u,x in enumerate(self.cells)if x==colour]
            if not marked:continue
            root=marked[0];disc=[-1]*self.N;low=[0]*self.N;sub=[0]*self.N;mandatory=set();tick=0
            def dfs(u,parent):
                nonlocal tick
                disc[u]=low[u]=tick;tick+=1;sub[u]=int(self.cells[u]==colour)
                for v in self.neighbours[u]:
                    if self.cells[v]==1-colour:continue
                    if disc[v]<0:
                        dfs(v,u);sub[u]+=sub[v];low[u]=min(low[u],low[v])
                        if self.cells[u]<0 and low[v]>=disc[u]and sub[v]>0:mandatory.add(u)
                    elif v!=parent:low[u]=min(low[u],disc[v])
            dfs(root,-1)
            separated=next((u for u in marked if disc[u]<0),None)
            if separated is not None:
                exc=Contradiction('disconnected known colour')
                if getattr(self,'capture_probe_failure',False):
                    exc.replay_detail=self.replay_separation(colour,root,separated,{u for u in range(self.N) if disc[u]>=0})
                raise exc
            for gate in sorted(mandatory):
                seen={root};q=[root]
                for u in q:
                    for v in self.neighbours[u]:
                        if v!=gate and self.cells[v]!=1-colour and v not in seen:seen.add(v);q.append(v)
                inside=next(u for u in marked if u not in seen)
                region={inside};q=[inside]
                for u in q:
                    for v in self.neighbours[u]:
                        if v!=gate and self.cells[v]!=1-colour and v not in region:region.add(v);q.append(v)
                walls=sorted({v for u in region for v in self.neighbours[u]if self.cells[v]==1-colour})
                self.cell(gate,colour,{'rule':'colour_articulation','gate':gate,'region':sorted(region),'inside_same_colour':inside,'outside_same_colour':root,'known_premises':walls,'uses_abstract_relations':False})
                return True
            for start,x in enumerate(self.cells):
                if x>=0 or disc[start]>=0:continue
                region={start};q=[start]
                for u in q:
                    for v in self.neighbours[u]:
                        if self.cells[v]!=1-colour and v not in region:region.add(v);q.append(v)
                walls=sorted({v for u in region for v in self.neighbours[u]if self.cells[v]==1-colour})
                self.cell(start,1-colour,{'rule':'colour_unreachable','excluded_colour':colour,'region':sorted(region),'outside_same_colour':root,'known_premises':walls,'uses_abstract_relations':False})
                return True
        return False

    def apply_patterns(self,sizes):
        counts=Counter(self.cells)
        for u,colour in enumerate(self.cells):
            if colour<0:continue
            r,c=divmod(u,self.m)
            for cond,goals,(lo,hi,left,right),pid,simple in self.by_size[2 if 4 in sizes else 3][colour]:
                if r+lo<0 or r+hi>=self.n or c+left<0 or c+right>=self.m:continue
                if not any(self.cells[(r+x)*self.m+c+y]<0 for x,y,v in goals):continue
                if not all(self.cells[(r+x)*self.m+c+y]==v for x,y,v in cond):continue
                witnesses=[]
                if not simple:
                    inside=Counter(self.cells[i*self.m+j]for i in range(r+lo,r+hi+1)for j in range(c+left,c+right+1))
                    if any(counts[k]<=inside[k]for k in(0,1)):continue
                    for colour2 in(0,1):
                        witnesses.append(next(v for v,z in enumerate(self.cells)if z==colour2 and not(r+lo<=v//self.m<=r+hi and c+left<=v%self.m<=c+right)))
                reason={'rule':'catalogue_pattern','pattern':pid,'clue_count':self.pattern_size[pid],
                        'premises':[[r+1,c+1,colour]]+[[r+x+1,c+y+1,v]for x,y,v in cond],
                        'outside_witnesses':witnesses,'known_premises':witnesses}
                for x,y,v in goals:self.cell((r+x)*self.m+c+y,v,reason)
                return

    def relation_path(self,start,end):
        graph=[[]for _ in range(self.N)]
        for e,z in enumerate(self.edge_state):
            if z>=0:
                u,v,*_=self.edges[e];graph[u].append((v,('edge',e)));graph[v].append((u,('edge',e)))
        for (u,v),z in self.extra.items():graph[u].append((v,('pair',(u,v))));graph[v].append((u,('pair',(u,v))))
        q=[start];prev={start:None}
        for u in q:
            if u==end:break
            for v,e in graph[u]:
                if v not in prev:prev[v]=(u,e);q.append(v)
        assert end in prev
        path=[];u=end
        while u!=start:a,e=prev[u];path.append((a,u,e));u=a
        return path[::-1]

    def relation_closure(self):
        d=XorDSU(self.N)
        for e,z in enumerate(self.edge_state):
            if z>=0:d.union(*self.edges[e][:2],z)
        for (u,v),z in self.extra.items():d.union(u,v,z)
        groups={}
        for u in range(self.N):a,x=d.find(u);groups.setdefault(a,[]).append((u,x))
        for members in groups.values():
            known=[(u,x)for u,x in members if self.cells[u]>=0]
            if not known:continue
            anchor,ax=known[0];base=self.cells[anchor]^ax
            for u,x in members:
                if self.cells[u]>=0:continue
                path=self.relation_path(anchor,u)
                reason={'rule':'colour_relation_closure','anchor':anchor,'relation_path':[[a,b,self.edge_state[e[1]]if e[0]=='edge'else self.extra[e[1]]]for a,b,e in path],
                        'relation_edges':[e[1]for a,b,e in path if e[0]=='edge'],'relation_pairs':[list(e[1])for a,b,e in path if e[0]=='pair'],'known_premises':sorted({anchor}|{v for a,b,e in path for v in(a,b)if self.cells[v]>=0})}
                self.cell(u,base^x,reason);return True
        return False

    def level5(self):
        if self.plain_connectivity():return
        if self.exit_connectivity_patterns():return
        if self.relation_closure():return
        d=self.dsu()
        for b in self.blocks:
            if all(self.cells[u]>=0 for u in b):continue
            ps=self.allowed(b,d);reason={'rule':'relation_2x2','block':list(b)}
            if self.forced_cells(b,ps,reason):return
        for b in self.blocks:
            if all(self.cells[u]>=0 for u in b):continue
            if self.pairs_from(b,self.allowed(b,d),d,{'rule':'relation_2x2','block':list(b)}):return
        # Relation-aware window inference remains explicit at level 5.
        for b,poss,masks,reason in self.window_data(d):
            if self.window_colours(b,poss,masks,reason):return

    def loop_step(self):
        graph=[[]for _ in range(self.V)]
        for e,z in enumerate(self.edge_state):
            if z==1:
                a,b=self.edges[e][2:];graph[a].append((b,e));graph[b].append((a,e))
        for e,z in enumerate(self.edge_state):
            if z>=0:continue
            a,b=self.edges[e][2:];q=[a];prev={a:None}
            for u in q:
                for v,ee in graph[u]:
                    if v not in prev:prev[v]=(u,ee);q.append(v)
            if b not in prev:continue
            # A completed all-internal cycle is allowed on optional-boundary boards.
            if self.out_optional and self.out not in prev and len(prev)==self.out:continue
            if len(prev)>=self.V:continue
            path=[];u=b
            while u!=a:p,ee=prev[u];path.append(ee);u=p
            known=sorted({u for ee in path for u in self.edges[ee][:2]if self.cells[u]>=0})
            return self.edge(e,0,{'rule':'no_premature_interface_loop','path_edges':path[::-1],'path_cells':[list(self.edges[ee][:2])for ee in path[::-1]],'component_vertices':len(path)+1,'known_premises':known})
        return False

    def boundary_level1(self):
        # Legacy name, deliberately invoked only from level 6 in v4.
        models,rims=self.boundary_domain();self.boundary_models=models
        templates=[''.join('WB'[(bits>>k)&1]for k in range(len(self.boundary)))for bits,z in models]
        premises=sorted({u for b in self.rim for u in b if self.cells[u]>=0})
        reason={'rule':'boundary_projection','models':len(models),'boundary_templates':templates,
                'boundary_order':self.boundary,'uses_boundary_parity':True,
                'known_premises':premises,'relation_edges':[e for e in self.boundary_edges if self.edge_state[e]>=0]}
        must=ms=(1<<len(self.boundary))-1;may=ys=0
        for bits,z in models:must&=bits;may|=bits;ms&=z;ys|=z
        for k,u in enumerate(self.boundary):
            if must>>k&1:self.cell(u,1,reason)
            elif not(may>>k&1):self.cell(u,0,reason)
            if ms>>k&1:self.edge(self.boundary_edges[k],1,reason)
            elif not(ys>>k&1):self.edge(self.boundary_edges[k],0,reason)
        for b,ps,mask,_ in rims:
            vals={bits&mask for bits,z in models}
            allowed=[p for p in self.basic_allowed(b)if sum(p[i]<<k for i,k in ps)in vals]
            self.forced_cells(b,allowed,{**reason,'rule':'boundary_rim_feedback','block':list(b)})

    def boundary_segments(self):
        # Existential boundary segments: no specific endpoint colour is guessed.
        L=len(self.boundary);clauses={}
        def add(col,positions,premises,block=None):
            positions=set(positions)
            if not positions:return
            starts=[k for k in positions if(k-1)%L not in positions]
            if len(starts)!=1:return
            start=starts[0];size=len(positions)
            if {(start+i)%L for i in range(size)}!=positions:return
            mask=sum(1<<k for k in positions);key=(col,mask)
            item={'colour':col,'cells':[self.boundary[(start+i)%L]for i in range(size)],'positions':sorted(positions),'start':start,'end':(start+size-1)%L,'mask':mask,'known_premises':list(premises)}
            if block is not None:item['source_block']=list(block)
            if key not in clauses or len(premises)<len(clauses[key]['known_premises']):clauses[key]=item
        for k,u in enumerate(self.boundary):
            if self.cells[u]>=0:add(self.cells[u],[k],[u])
        for b in self.rim:
            ps=[(i,self.bpos[u])for i,u in enumerate(b)if u in self.bpos]
            allowed=self.basic_allowed(b)
            if not allowed: raise Contradiction('no local completion')
            for col in(0,1):
                if any(self.cells[b[i]]==col for i,k in ps):continue
                if all(any(p[i]==col for i,k in ps)for p in allowed):
                    add(col,[k for i,k in ps if self.cells[b[i]]<0],[u for u in b if self.cells[u]>=0],b)
        unknown=sum(1<<k for k,u in enumerate(self.boundary)if self.cells[u]<0)
        def arc(a,b):
            mask=0;k=(a+1)%L
            while k!=b:mask|=1<<k;k=(k+1)%L
            return mask
        by_colour={col:sorted([x for (c,m),x in clauses.items()if c==col],key=lambda x:len(x['cells']))for col in(0,1)}
        for col in(0,1):
            same=by_colour[col];other=by_colour[1-col]
            for i,A in enumerate(same):
                for B in same[:i]:
                    if A['mask']&B['mask']:continue
                    gap1=arc(A['end'],B['start']);gap2=arc(B['end'],A['start'])
                    for forced,blocked in((gap1,gap2),(gap2,gap1)):
                        if not forced&unknown:continue
                        C=next((c for c in other if not c['mask']&~blocked),None)
                        if C is None:continue
                        certificate=[{k:v for k,v in x.items()if k not in('mask','start','end','positions')}for x in(A,B,C)]
                        reason={'rule':'boundary_segment_connection','colour_required':col,'red_regions':[A['cells'],B['cells']],'blue_region':C['cells'],
                                'arc':[self.boundary[k]for k in range(L)if forced>>k&1],
                                'existence_clauses':certificate,'known_premises':sorted({u for x in(A,B,C)for u in x['known_premises']}),'uses_abstract_relations':False}
                        for k,u in enumerate(self.boundary):
                            if forced>>k&1:
                                if self.cells[u] not in (-1,col): raise Contradiction('boundary segment conflicts with known cell')
                                if self.cells[u]<0:self.cell(u,col,reason)
                        return True
        return False

    def boundary_colours_only(self):
        white=black=0
        for k,u in enumerate(self.boundary):
            if self.cells[u]==0:white|=1<<k
            elif self.cells[u]==1:black|=1<<k
        models=[(bits,z)for bits,z in self._all_boundary_models if not bits&white and bits&black==black]
        rims=[]
        for b in self.rim:
            ps=[(i,self.bpos[u])for i,u in enumerate(b)if u in self.bpos]
            mask=sum(1<<k for i,k in ps);allowed=self.basic_allowed(b)
            if not allowed: raise Contradiction('no local completion')
            vals={sum(p[i]<<k for i,k in ps)for p in allowed}
            models=[(bits,z)for bits,z in models if bits&mask in vals]
            rims.append((b,ps,mask))
        if not models: raise Contradiction('no colour-only boundary model')
        templates=[''.join('WB'[(bits>>k)&1]for k in range(len(self.boundary)))for bits,z in models]
        reason={'rule':'boundary_projection','models':len(models),'boundary_templates':templates,
                'boundary_order':self.boundary,'uses_boundary_parity':True,'uses_abstract_relations':False,
                'known_premises':sorted({u for b in self.rim for u in b if self.cells[u]>=0})}
        must=ms=(1<<len(self.boundary))-1;may=ys=0
        for bits,z in models:must&=bits;may|=bits;ms&=z;ys|=z
        for k,u in enumerate(self.boundary):
            if must>>k&1:self.cell(u,1,reason)
            elif not(may>>k&1):self.cell(u,0,reason)
            if ms>>k&1:self.edge(self.boundary_edges[k],1,reason)
            elif not(ys>>k&1):self.edge(self.boundary_edges[k],0,reason)
        for b,ps,mask in rims:
            vals={bits&mask for bits,z in models}
            allowed=[p for p in self.basic_allowed(b)if sum(p[i]<<k for i,k in ps)in vals]
            self.forced_cells(b,allowed,{**reason,'rule':'boundary_rim_feedback','block':list(b)})

    def run_level(self,level):
        self.current_tier=level;self.phase='v4:level'+str(level)
        if level==1:self.level1()
        elif level==2:
            old=len(self.log)
            if self.simple_boundary():return
            if self.boundary_segments():return
            self.boundary_colours_only()
        elif level==3:self.apply_patterns({4,5})
        elif level==4:self.apply_patterns({6})
        elif level==5:self.windows_4x4_3x5()
        elif level==6:self.level5()
        elif level==7:self.level6()
        else:raise ValueError(level)

    def level6(self):
        old=len(self.log)
        self.boundary_level1()
        if len(self.log)>old:return
        if self.loop_step():return
        self.basic_connectivity() # explicitly relation-aware; never grade 1
        if len(self.log)>old:return
        self.dual_cuts()
        if len(self.log)==old:self.rectangle_balance()

    def difficulty(self):
        result=super().difficulty()
        if result is not None:result.update({'rating_version':'v4','human_difficulty_calibrated':False,'max_level_name':LEVEL_NAMES[result['max_level']]})
        return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('input');parser.add_argument('--out',default='graded_result');parser.add_argument('--max-level',type=int,default=7);parser.add_argument('--max-clues',type=int,default=6);args=parser.parse_args()
    root=Path(__file__).resolve().parent;patterns=[p for p in json.loads((root/'patterns.json').read_text())['boards']if len(p['clues'])<=args.max_clues]
    rows,n,m=load_puzzle(Path(args.input));start=time.monotonic();s=GradedSolver(rows,patterns,args.max_level,args.max_clues);solved=s.solve();out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    grid=[''.join('.'if x<0 else'WB'[x]for x in s.cells[r*m:(r+1)*m])for r in range(n)];(out/'result.txt').write_text(f'{n} {m}\n'+'\n'.join(grid)+'\n')
    apps={}
    for e in s.log:apps.setdefault(e['application'],e)
    usage={};exit_usage={}
    for e in apps.values():
        if e.get('rule')=='catalogue_pattern':
            item=usage.setdefault(str(e['pattern']),{'clue_count':e['clue_count'],'applications':0});item['applications']+=1
        if e.get('rule')=='exit_connectivity_pattern':
            item=exit_usage.setdefault(e['exit_pattern'],{'weight':e['weight'],'exit_count':e['exit_count'],'applications':0});item['applications']+=1
    summary={'rating_version':'v4','human_difficulty_calibrated':False,'solved':solved,'rows':n,'cols':m,'initial_givens':sum(x>=0 for x in s.initial),'deduced_cells':sum(a<0<=b for a,b in zip(s.initial,s.cells)),'unknown_cells':s.cells.count(-1),'difficulty':s.difficulty(),'partial_max_level':max(s.level_uses,default=0),'applications_by_level':{str(i):s.level_uses[i]for i in range(1,8)},'applications':s.applications,'max_allowed_level':args.max_level,'catalogue_pattern_usage':usage,'six_clue_catalogue_applications':sum(x['applications']for x in usage.values()if x['clue_count']==6),'exit_pattern_usage':exit_usage,'exit_pattern_applications':sum(x['applications']for x in exit_usage.values()),'deductions_by_rule':dict(Counter(e['rule']for e in s.log)),'seconds':time.monotonic()-start,'method':'v4: 1 elementary, 2 colour-only whole-boundary, 3 four/five-clue, 4 six-clue, 5 windows, 6 connectivity/relations, 7 interface; no global guessing.'}
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));(out/'log.json').write_text(json.dumps(s.log,ensure_ascii=False,indent=2));(out/'difficulty.txt').write_text(json.dumps({k:summary[k]for k in ['rating_version','solved','unknown_cells','difficulty','applications_by_level']},ensure_ascii=False,indent=2));print(json.dumps({k:summary[k]for k in ['solved','unknown_cells','difficulty','applications_by_level','seconds']},ensure_ascii=False),flush=True)
if __name__=='__main__':main()
