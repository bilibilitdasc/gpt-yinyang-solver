#!/usr/bin/env python3
"""Tiered deterministic Yin-Yang solver with a human-oriented difficulty score.

No global guessing, SAT solver, or backtracking is used. The only runtime
exhaustive search is inside fixed-size 4x4 / 3x5 / 5x3 windows. Exit patterns
are preverified finite rules matched to arbitrary-size known components.
"""
from __future__ import annotations
from contradiction import Contradiction

import argparse
import json
import math
import time
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Iterable

from solver import Improved, VALID, window_masks
from solve_yinyang import Solver, XorDSU

LEVEL_NAMES = {
    1: "平凡推理、边界推理",
    2: "4～5子定式",
    3: "6子定式",
    4: "局部窗口枚举",
    5: "出口连通性定式、同异色性推理",
    6: "界面推理",
}

WINDOWS = ((4, 4), (3, 5), (5, 3))


@lru_cache(None)
def window_connectivity_catalog(h: int, w: int):
    """Precompute 2x2-valid local fillings and their monochromatic components."""
    full, masks = window_masks(h, w)
    count = full.bit_length()
    size = h * w
    all_cells = (1 << size) - 1
    neighbours = []
    for i in range(size):
        r, c = divmod(i, w)
        z = 0
        for rr, cc in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if 0 <= rr < h and 0 <= cc < w:
                z |= 1 << (rr * w + cc)
        neighbours.append(z)

    assignments = []
    components = []
    colour_masks = []
    for k in range(count):
        bits = 0
        for i in range(size):
            if (masks[i] >> k) & 1:
                bits |= 1 << i
        assignments.append(bits)
        cmasks = (all_cells ^ bits, bits)  # white, black; colour codes are 0, 1
        colour_masks.append(cmasks)
        comps_by_colour = []
        for colour_mask in cmasks:
            unseen = colour_mask
            comps = []
            while unseen:
                seed = unseen & -unseen
                comp = 0
                frontier = seed
                while frontier:
                    comp |= frontier
                    around = 0
                    f = frontier
                    while f:
                        bit = f & -f
                        idx = bit.bit_length() - 1
                        around |= neighbours[idx]
                        f ^= bit
                    frontier = around & colour_mask & ~comp
                comps.append(comp)
                unseen &= ~comp
            comps_by_colour.append(tuple(comps))
        components.append(tuple(comps_by_colour))
    return full, masks, tuple(assignments), tuple(colour_masks), tuple(components)


@lru_cache(maxsize=65536)
def local_models(h,w,k0,k1,exits,outside0,outside1,rels=()):
    full,masks,assignments,colours,comps=window_connectivity_catalog(h,w)
    poss=full
    for i in range(h*w):
        if k0>>i&1:poss&=full^masks[i]
        if k1>>i&1:poss&=masks[i]
    for i,j,z in rels:
        mask=masks[i]^masks[j];poss&=mask if z else full^mask
    valid=0
    while poss:
        bit=poss&-poss;poss^=bit;k=bit.bit_length()-1
        if all(all((part&exits) or (not outside and part==colours[k][v]) for part in comps[k][v]) for v,outside in ((0,outside0),(1,outside1))):valid|=bit
    return valid


@lru_cache(None)
def exit_pattern_index(path: str, max_weight: int):
    """Compile verified finite patterns; runtime only matches their premises."""
    from itertools import product
    index = {}
    seen = set()
    for pattern in json.loads(Path(path).read_text(encoding='utf-8'))['patterns']:
        if pattern['weight'] > max_weight:
            continue
        for swap, sr, sc in product((False, True), (-1, 1), (-1, 1)):
            def point(r, c):
                return ((c if swap else r) * sr, (r if swap else c) * sc)
            exits = sorted(point(r, c) for r, c, t in pattern['premise'] if t == 'E')
            ar, ac = exits[0]
            shape = tuple((r-ar, c-ac) for r, c in exits)
            clues = tuple(sorted((*point(r,c), int(t=='B')) for r,c,t in pattern['premise'] if t!='E'))
            clues = tuple((r-ar,c-ac,v) for r,c,v in clues)
            goals = tuple((typ,tuple(sorted((point(r,c)[0]-ar,point(r,c)[1]-ac) for r,c in cc)),v)
                          for typ,cc,v in pattern['conclusions'])
            key = (shape, clues, goals)
            if key in seen:
                continue
            seen.add(key)
            index.setdefault(shape, []).append((clues, goals, pattern['id'], pattern['weight']))
    return index


class GradedSolver(Improved):
    def __init__(self, rows: list[str], patterns: list[dict], max_level=6, max_exit_weight=6):
        # Solver.__init__ fixes a few parity-forbidden boundary edges.  Those
        # are structural axioms, not deductions to be counted in the score.
        self.current_tier = 1
        super().__init__(rows, patterns)
        self.pattern_size = {p["id"]: len(p["clues"]) for p in patterns}
        self.rounds = []
        self.level_uses = Counter()
        self.applications = []
        self.max_level = max_level
        self.max_exit_weight = max_exit_weight
        self.exit_index = exit_pattern_index(str(Path(__file__).with_name('exit_patterns.json')), max_exit_weight)
        self.by_size = {k: [[v for v in vs if (2 if self.pattern_size[v[3]]<=5 else 3)==k] for vs in self.variants] for k in (2,3)}
        self.sync_edges()

    # ---------- Proof-log primitives ----------
    def cell(self, u: int, colour: int, reason: dict) -> bool:
        if self.cells[u] >= 0:
            if self.cells[u] != colour: raise Contradiction(("cell contradiction", divmod(u, self.m), colour, reason))
            return False
        self.cells[u] = colour
        self.log.append({
            "kind": "cell", "row": u // self.m + 1, "col": u % self.m + 1,
            "colour": colour, "tier": self.current_tier,
            "tier_name": LEVEL_NAMES[self.current_tier],
            "phase": self.phase, **reason,
        })
        for v,e in self.cell_edges[u]:
            if self.cells[v]>=0:
                self.edge(e,colour^self.cells[v],{'rule':'known_colour_bookkeeping'})
        return True

    def edge(self, e: int, different: int, reason: dict) -> bool:
        if self.edge_state[e] >= 0:
            if self.edge_state[e] != different: raise Contradiction(("interface contradiction", e, different, reason))
            return False
        self.edge_state[e] = different
        # Initial parity restrictions are part of the model, not puzzle work.
        if self.phase == "initial" and reason.get("rule") == "boundary_parity":
            return True
        u, v, _, _ = self.edges[e]
        if self.cells[u]>=0 and self.cells[v]>=0:
            assert self.cells[u]^self.cells[v]==different
            return True # bookkeeping, not a scored deduction
        self.log.append({
            "kind": "edge", "id": e, "cells": [u, v],
            "different": different, "tier": self.current_tier,
            "tier_name": LEVEL_NAMES[self.current_tier],
            "phase": self.phase, **reason,
        })
        return True

    def pair(self, u: int, v: int, different: int, d, reason: dict) -> bool:
        a, x = d.find(u)
        b, y = d.find(v)
        if a == b:
            if x ^ y != different: raise Contradiction(('pair contradiction',u,v,different,reason))
            return False
        d.union(u, v, different)
        key = tuple(sorted((u, v)))
        if key in self.by_pair:
            return self.edge(self.by_pair[key],different,reason)
        old = self.extra.get(key)
        if old is not None:
            assert old == different
            return False
        self.extra[key] = different
        self.log.append({
            "kind": "pair", "cells": list(key), "different": different,
            "tier": self.current_tier, "tier_name": LEVEL_NAMES[self.current_tier],
            "phase": self.phase, **reason,
        })
        return True

    # ---------- Level 1: elementary rules, without DSU relation closure ----------
    def sync_edges(self):
        for e,(u,v,*_) in enumerate(self.edges):
            if self.cells[u]>=0 and self.cells[v]>=0:
                self.edge(e,self.cells[u]^self.cells[v],{'rule':'known_colour_bookkeeping'})

    def direct_edges(self):
        for e,(u,v,*_) in enumerate(self.edges):
            z=self.edge_state[e]
            if z<0:continue
            if self.cells[u]>=0 and self.cells[v]<0:
                self.cell(v,self.cells[u]^z,{'rule':'direct_edge_colour','edge':e})
            elif self.cells[v]>=0 and self.cells[u]<0:
                self.cell(u,self.cells[v]^z,{'rule':'direct_edge_colour','edge':e})

    def basic_allowed(self,b):
        es=[(i,j,self.edge_state[self.by_pair[tuple(sorted((b[i],b[j])))]] ) for i,j in ((0,1),(0,2),(1,3),(2,3))]
        return [p for p in VALID if all(self.cells[u]<0 or self.cells[u]==p[i] for i,u in enumerate(b)) and all(z<0 or p[i]^p[j]==z for i,j,z in es)]

    def forced_cells(self,b,allowed,reason):
        if not allowed: raise Contradiction(("no local completion",b))
        old=len(self.log)
        for i,u in enumerate(b):
            if self.cells[u]<0 and all(p[i]==allowed[0][i] for p in allowed):self.cell(u,allowed[0][i],reason)
        return len(self.log)>old

    def basic_2x2(self):
        for b in self.blocks:
            if all(self.cells[u]>=0 for u in b):continue
            self.forced_cells(b,self.basic_allowed(b),{'rule':'basic_2x2','block':list(b)})

    def boundary_domain(self,d=None):
        white=black=present=absent=0
        for k,u in enumerate(self.boundary):
            v=self.cells[u];z=self.edge_state[self.boundary_edges[k]]
            if v==0:white|=1<<k
            if v==1:black|=1<<k
            if z==0:absent|=1<<k
            if z==1:present|=1<<k
        models=[(b,z) for b,z in self.boundary_models if not b&white and b&black==black and not z&absent and z&present==present]
        if d is not None:
            groups={}
            for k,u in enumerate(self.boundary):
                a,x=d.find(u)
                if a in groups:
                    j,y=groups[a];mask=(1<<k)|(1<<j)
                    models=[(b,z) for b,z in models if (b&mask).bit_count()%2==x^y]
                else:groups[a]=(k,x)
        rims=[]
        for b in self.rim:
            ps=[(i,self.bpos[u]) for i,u in enumerate(b) if u in self.bpos]
            mask=sum(1<<k for i,k in ps)
            allowed=self.basic_allowed(b) if d is None else self.allowed(b,d)
            if not allowed: raise Contradiction(("no local completion",b))
            vals={sum(p[i]<<k for i,k in ps) for p in allowed}
            if len(vals)<1<<len(ps):models=[(x,z) for x,z in models if x&mask in vals]
            rims.append((b,ps,mask,allowed))
        if not models: raise Contradiction('no legal boundary')
        return models,rims

    def boundary_colours(self,models,rule):
        must=ms=(1<<len(self.boundary))-1;may=ys=0
        for b,z in models:must&=b;may|=b;ms&=z;ys|=z
        reason={'rule':rule,'models':len(models)}
        old=len(self.log)
        for k,u in enumerate(self.boundary):
            if must>>k&1:self.cell(u,1,reason)
            elif not(may>>k&1):self.cell(u,0,reason)
            if ms>>k&1:self.edge(self.boundary_edges[k],1,reason)
            elif not(ys>>k&1):self.edge(self.boundary_edges[k],0,reason)
        return len(self.log)>old

    def boundary_level1(self):
        models,rims=self.boundary_domain()
        self.boundary_models=models
        self.boundary_colours(models,'boundary_projection')
        for b,ps,mask,_ in rims:
            vals={x&mask for x,_ in models}
            allowed=[p for p in self.basic_allowed(b) if sum(p[i]<<k for i,k in ps) in vals]
            self.forced_cells(b,allowed,{'rule':'boundary_rim_feedback','block':list(b),'models':len(models)})

    def basic_connectivity(self):
        # Ordinary reachability/articulation, plus explicit adjacent walls.
        for colour in (0,1):
            marked=[u for u,c in enumerate(self.cells) if c==colour]
            if not marked:continue
            disc=[-1]*self.N;low=[0]*self.N;sub=[0]*self.N;tick=0;mandatory=set()
            def dfs(u,parent):
                nonlocal tick
                disc[u]=low[u]=tick;tick+=1;sub[u]=int(self.cells[u]==colour)
                for v,e in self.cell_edges[u]:
                    if self.cells[v]==1-colour or self.edge_state[e]==1:continue
                    if disc[v]<0:
                        dfs(v,u);sub[u]+=sub[v];low[u]=min(low[u],low[v])
                        if self.cells[u]<0 and low[v]>=disc[u] and sub[v]>0:mandatory.add(u)
                    elif v!=parent:low[u]=min(low[u],disc[v])
            dfs(marked[0],-1)
            if not all(disc[u]>=0 for u in marked): raise Contradiction(('colour disconnected',colour))
            for u,c in enumerate(self.cells):
                if c<0 and disc[u]<0:self.cell(u,1-colour,{'rule':'colour_unreachable','excluded_colour':colour})
            for u in sorted(mandatory):self.cell(u,colour,{'rule':'colour_articulation','colour_required':colour})

    def level1(self):
        self.sync_edges()
        self.direct_edges()
        self.basic_2x2()
        self.boundary_level1()
        self.degree()
        self.avoid_loops()
        self.direct_edges()
        self.basic_connectivity()

    # ---------- Levels 2 and 3: catalogue patterns ----------
    def apply_patterns(self, sizes: set[int]) -> None:
        counts = Counter(self.cells)
        for u, colour in enumerate(self.cells):
            if colour < 0:
                continue
            r, c = divmod(u, self.m)
            for cond, goals, (lo, hi, left, right), pid, simple in self.by_size[2 if 4 in sizes else 3][colour]:
                if r + lo < 0 or r + hi >= self.n or c + left < 0 or c + right >= self.m:
                    continue
                if not any(self.cells[(r+x)*self.m+c+y]<0 for x,y,v in goals):continue
                if not all(self.cells[(r + x) * self.m + c + y] == v for x, y, v in cond):
                    continue
                if not simple:
                    inside = Counter(
                        self.cells[i * self.m + j]
                        for i in range(r + lo, r + hi + 1)
                        for j in range(c + left, c + right + 1)
                    )
                    # These catalogue patterns rely on both colours existing
                    # outside the local pattern's bounding rectangle.
                    if any(counts[k] <= inside[k] for k in (0, 1)):
                        continue
                premises = [[r + 1, c + 1, colour]] + [
                    [r + x + 1, c + y + 1, v] for x, y, v in cond
                ]
                reason = {"rule": "catalogue_pattern", "pattern": pid,
                          "clue_count": self.pattern_size[pid], "premises": premises}
                for x, y, v in goals:
                    self.cell((r + x) * self.m + c + y, v, reason)
                return

    # ---------- Level 4: fixed windows, all current clues ----------
    def window_data(self,d=None):
        totals=Counter(self.cells)
        anchor=d.find(self.N) if d is not None else None
        for h,w in WINDOWS:
            if h>self.n or w>self.m:continue
            full,masks,*_=window_connectivity_catalog(h,w)
            for r in range(self.n-h+1):
                for c in range(self.m-w+1):
                    b=tuple((r+i)*self.m+c+j for i in range(h) for j in range(w))
                    k0=k1=0;rels=[];reps={}
                    for i,u in enumerate(b):
                        z=self.cells[u]
                        if d is not None:
                            a,x=d.find(u)
                            if a==anchor[0]:z=x^anchor[1]
                            elif a in reps:
                                j,y=reps[a];rels.append((j,i,x^y))
                            else:reps[a]=(i,x)
                        if z==0:k0|=1<<i
                        elif z==1:k1|=1<<i
                    if (k0|k1).bit_count()==h*w:continue
                    exits=0
                    for i,u in enumerate(b):
                        rr,cc=divmod(u,self.m)
                        if (rr==r and r>0) or (rr==r+h-1 and rr+1<self.n) or (cc==c and c>0) or (cc==c+w-1 and cc+1<self.m):exits|=1<<i
                    # Only window clues are fixed. Outside known colours are
                    # used solely to check the no-sealed-component condition.
                    inside=Counter(self.cells[u] for u in b)
                    outside0=totals[0]>inside[0];outside1=totals[1]>inside[1]
                    poss=local_models(h,w,k0,k1,exits,outside0,outside1,tuple(rels))
                    if not poss: raise Contradiction(('no local completion',r,c,h,w))
                    reason={'rule':'local_window_enumeration' if d is None else 'relation_window','window':[r+1,c+1,h,w], 'fixed_clues':inside[0]+inside[1],'local_models':poss.bit_count(),'relations':[list(x) for x in rels]}
                    yield b,poss,masks,reason

    def window_colours(self,b,poss,masks,reason):
        old=len(self.log)
        for i,u in enumerate(b):
            if self.cells[u]>=0:continue
            z=poss&masks[i]
            if z==poss or not z:self.cell(u,int(bool(z)),reason)
        return len(self.log)>old

    def windows_4x4_3x5(self):
        for b,poss,masks,reason in self.window_data():
            if self.window_colours(b,poss,masks,reason):return

    # ---------- Level 5: exit-connectivity patterns, then same/different ----------
    def exit_connectivity_patterns(self):
        """Contract arbitrarily shaped known components; match <=6 weight rules.

        A certificate records the component, every possible exit, an outside
        same-colour stone, and the ordinary local clues. No cell is tried.
        """
        totals=Counter(self.cells)
        visited=set()
        for start,colour in enumerate(self.cells):
            if colour<0 or start in visited:
                continue
            component=[start];visited.add(start);exits=set()
            for u in component:
                for v,e in self.cell_edges[u]:
                    if self.cells[v]==colour and v not in visited:
                        visited.add(v);component.append(v)
                    elif self.cells[v]<0 and self.edge_state[e]!=1:
                        exits.add(v)
            if totals[colour]<=len(component) or len(exits) not in (2,3):
                continue
            exits=sorted(exits);ar,ac=divmod(exits[0],self.m)
            shape=tuple((u//self.m-ar,u%self.m-ac) for u in exits)
            for clues,goals,pid,weight in self.exit_index.get(shape,()):
                pts=[(ar+r,ac+c) for r,c,v in clues]
                pts += [(ar+r,ac+c) for typ,cc,v in goals for r,c in cc]
                if any(not(0<=r<self.n and 0<=c<self.m) for r,c in pts):
                    continue
                flip=1-colour
                if not all(self.cells[(ar+r)*self.m+ac+c]==v^flip for r,c,v in clues):
                    continue
                d=self.dsu();new=False
                for typ,cc,v in goals:
                    us=[(ar+r)*self.m+ac+c for r,c in cc]
                    if typ=='cell':
                        new |= self.cells[us[0]]<0
                    else:
                        new |= d.find(us[0])[0]!=d.find(us[1])[0]
                if not new:
                    continue
                comp_set=set(component)
                outside=next(u for u,c in enumerate(self.cells) if c==colour and u not in comp_set)
                reason={'rule':'exit_connectivity_pattern','exit_pattern':'X'+pid,
                        'weight':weight,'exit_count':len(exits),'component_colour':colour,
                        'component':component,'exits':exits,'outside_same_colour':outside,
                        'premises':[[ar+r+1,ac+c+1,v^flip] for r,c,v in clues]}
                old=len(self.log)
                for typ,cc,v in goals:
                    us=[(ar+r)*self.m+ac+c for r,c in cc]
                    if typ=='cell':
                        self.cell(us[0],v^flip,reason)
                    else:
                        self.pair(us[0],us[1],v,d,reason)
                if len(self.log)>old:
                    return True
        return False

    def relation_closure(self):
        # Do not join all known colours through a virtual anchor here: one
        # actual connected relation class is one application.
        d=XorDSU(self.N)
        for e,z in enumerate(self.edge_state):
            if z>=0:d.union(*self.edges[e][:2],z)
        for (u,v),z in self.extra.items():d.union(u,v,z)
        groups={}
        for u in range(self.N):
            a,x=d.find(u);groups.setdefault(a,[]).append((u,x))
        for members in groups.values():
            known=[(u,x) for u,x in members if self.cells[u]>=0]
            if not known:continue
            base=self.cells[known[0][0]]^known[0][1]
            assert all(self.cells[u]^x==base for u,x in known)
            new=[(u,base^x) for u,x in members if self.cells[u]<0]
            if new:
                reason={'rule':'colour_relation_closure','anchor':known[0][0]}
                for u,z in new:self.cell(u,z,reason)
                return True
        for e,(u,v,*_) in enumerate(self.edges):
            if self.edge_state[e]>=0:continue
            a,x=d.find(u);b,y=d.find(v)
            if a==b:return self.edge(e,x^y,{'rule':'transitive_adjacent_relation'})
        return False

    def pairs_from(self,b,allowed,d,reason):
        old=len(self.log)
        for i,u in enumerate(b):
            if self.cells[u]>=0:continue
            for j in range(i):
                v=b[j]
                if self.cells[v]>=0:continue
                z=allowed[0][i]^allowed[0][j]
                if all(p[i]^p[j]==z for p in allowed):self.pair(u,v,z,d,reason)
        return len(self.log)>old

    def level5(self):
        if self.relation_closure():return
        d=self.dsu()
        # First try direct colour deductions using established relations.
        for b in self.blocks:
            if all(self.cells[u]>=0 for u in b):continue
            if self.forced_cells(b,self.allowed(b,d),{'rule':'relation_2x2','block':list(b)}):return
        models,rims=self.boundary_domain(d)
        if self.boundary_colours(models,'boundary_relation_projection'):return
        for b,ps,mask,allowed in rims:
            vals={x&mask for x,_ in models}
            allowed=[p for p in allowed if sum(p[i]<<k for i,k in ps) in vals]
            if self.forced_cells(b,allowed,{'rule':'boundary_relation_rim','block':list(b),'models':len(models)}):return
        # Try all relation-aware windows for colour deductions before adding
        # new pair facts. Retain the first useful pair application as a fallback.
        candidate=None
        for b,poss,masks,reason in self.window_data(d):
            if self.window_colours(b,poss,masks,reason):return
            if candidate is not None:continue
            new=[]
            for i,u in enumerate(b):
                if self.cells[u]>=0:continue
                for j in range(i):
                    v=b[j]
                    if self.cells[v]>=0 or d.find(u)[0]==d.find(v)[0]:continue
                    z=poss&(masks[i]^masks[j])
                    if z==poss or not z:new.append((u,v,int(bool(z))))
            if new:candidate=(new,reason)
        # Prefer elementary sources of relations to larger windows.
        for b in self.blocks:
            if all(self.cells[u]>=0 for u in b):continue
            if self.pairs_from(b,self.allowed(b,d),d,{'rule':'relation_2x2','block':list(b)}):return
        for b,ps,mask,allowed in rims:
            vals={x&mask for x,_ in models}
            allowed=[p for p in allowed if sum(p[i]<<k for i,k in ps) in vals]
            if self.pairs_from(b,allowed,d,{'rule':'boundary_relation_rim','block':list(b),'models':len(models)}):return
        signatures={};full=(1<<len(models))-1
        for k,u in enumerate(self.boundary):
            if self.cells[u]>=0:continue
            sig=sum(((b>>k)&1)<<i for i,(b,_) in enumerate(models))
            for key,z in ((sig,0),(full^sig,1)):
                if key in signatures and self.pair(u,signatures[key],z,d,{'rule':'boundary_domain_relation'}):return
            signatures.setdefault(sig,u)
        if candidate is not None:
            new,reason=candidate
            for u,v,z in new:self.pair(u,v,z,d,reason)

    # ---------- Level 6: advanced interface cuts and parity ----------
    def level6(self):
        old=len(self.log)
        self.dual_cuts()
        if len(self.log)==old:self.rectangle_balance()

    def run_level(self, level: int) -> None:
        self.current_tier = level
        if level == 1:
            self.phase = "level1:elementary_and_boundary"
            self.level1()
        elif level == 2:
            self.phase = "level2:four_five_clue_patterns"
            self.apply_patterns({4, 5})
        elif level == 3:
            self.phase = "level3:six_clue_patterns"
            self.apply_patterns({6})
        elif level == 4:
            self.phase = "level4:local_windows"
            self.windows_4x4_3x5()
        elif level == 5:
            self.phase = "level5:exit_patterns_and_same_different"
            if not self.exit_connectivity_patterns():
                self.level5()
        elif level == 6:
            self.phase = "level6:interface"
            self.level6()
        else:
            raise ValueError(level)

    def record_application(self,level,old):
        events=self.log[old:];groups=[]
        for e in events:
            # For tier 1, group deductions made by the same basic structure.
            # Tiers 2..6 have exactly one successful technique invocation.
            key=(e.get('rule'),str(e.get('block',e.get('vertex',e.get('edge',e.get('excluded_colour',e.get('colour_required','')))))))
            if not groups or (level==1 and key!=groups[-1][0]):groups.append((key,[]))
            groups[-1][1].append(e)
        for _,group in groups:
            i=len(self.applications)+1
            for e in group:e['application']=i
            self.applications.append(dict(id=i,level=level,rule=group[0]['rule'],facts=len(group),cells=sum(e['kind']=='cell' for e in group)))
            self.level_uses[level]+=1

    def solve(self):
        limit=self.N*self.N+self.N+len(self.edges)+100
        for iteration in range(1,limit+1):
            before=self.cells.count(-1);old=len(self.log);used=None
            if not before:break
            for level in range(1,self.max_level+1):
                self.run_level(level)
                if len(self.log)>old:
                    used=level;self.record_application(level,old);break
            self.rounds.append(dict(round=iteration,used_level=used,new_facts=len(self.log)-old,unknown_cells=self.cells.count(-1),new_cells=before-self.cells.count(-1)))
            if used is None or -1 not in self.cells:break
        else:raise RuntimeError('monotone deduction limit exceeded')
        self.verify()
        if -1 not in self.cells:assert all(self.cells[u]^self.cells[v]==z for (u,v),z in self.extra.items())
        return -1 not in self.cells

    def difficulty(self):
        if -1 in self.cells:return None
        level=max(self.level_uses,default=0);count=self.level_uses[level]
        tenths=min(9,count.bit_length()) if count else 0
        return dict(score=round(level+tenths/10,1),max_level=level,max_level_name=LEVEL_NAMES.get(level,'无推理'),hardest_level_applications=count,fraction=tenths/10,fraction_formula='0.1 * min(9, ceil(log2(H + 1)))')


def load_puzzle(path: Path) -> tuple[list[str], int, int]:
    lines = [x.strip() for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    n, m = map(int, lines[0].split())
    rows = lines[1:]
    if len(rows) != n or any(len(row) != m or any(ch not in "BW." for ch in row) for row in rows):
        raise ValueError("input must contain n rows of m characters from B, W, .")
    return rows, n, m


def main() -> None:
    ap = argparse.ArgumentParser(description="Tiered deterministic Yin-Yang solver and difficulty rater")
    ap.add_argument("input", help="text puzzle: n m followed by B/W/. rows")
    ap.add_argument("--patterns", default=str(Path(__file__).with_name("patterns.json")))
    ap.add_argument("--out", default="graded_result")
    ap.add_argument("--max-clues", type=int, choices=range(7), default=6, help="largest ordinary clue count / exit-pattern total weight (default 6)")
    ap.add_argument("--max-level",type=int,choices=range(1,7),default=6)
    args = ap.parse_args()

    rows, n, m = load_puzzle(Path(args.input))
    doc = json.loads(Path(args.patterns).read_text(encoding="utf-8"))
    patterns = [p for p in doc["boards"] if len(p["clues"]) <= args.max_clues]

    start = time.monotonic()
    solver = GradedSolver(rows, patterns, args.max_level, args.max_clues)
    solved = solver.solve()
    elapsed = time.monotonic() - start
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    grid = ["".join("." if x < 0 else "W" if x == 0 else "B"
                    for x in solver.cells[r * m:(r + 1) * m]) for r in range(n)]
    (out / "result.txt").write_text(f"{n} {m}\n" + "\n".join(grid) + "\n", encoding="utf-8")

    difficulty = solver.difficulty() if solved else None
    by_level = Counter(str(e["tier"]) for e in solver.log if e.get("tier", 0) > 0)
    by_rule = Counter(e.get("rule", e.get("kind", "unknown")) for e in solver.log)
    first_events={}
    for e in solver.log:
        first_events.setdefault(e['application'],e)
    catalogue_usage={}
    exit_usage={}
    for e in first_events.values():
        if e.get('rule')=='catalogue_pattern':
            item=catalogue_usage.setdefault(str(e['pattern']),{'clue_count':e['clue_count'],'applications':0})
            item['applications']+=1
        elif e.get('rule')=='exit_connectivity_pattern':
            item=exit_usage.setdefault(e['exit_pattern'],{'weight':e['weight'],'exit_count':e['exit_count'],'applications':0})
            item['applications']+=1
    summary = {
        "solved": solved,
        "rows": n, "cols": m,
        "initial_givens": sum(x >= 0 for x in solver.initial),
        "deduced_cells": sum(a < 0 <= b for a, b in zip(solver.initial, solver.cells)),
        "unknown_cells": solver.cells.count(-1),
        "max_clues": args.max_clues,
        "difficulty": difficulty,
        "partial_max_level": max(solver.level_uses, default=0),
        "deductions_by_level": dict(by_level),
        "applications_by_level": {str(i):solver.level_uses[i] for i in range(1,7)},
        "applications": solver.applications,
        "max_allowed_level": args.max_level,
        "deductions_by_rule": dict(by_rule),
        "catalogue_pattern_usage":catalogue_usage,
        "six_clue_catalogue_applications":sum(x['applications'] for x in catalogue_usage.values() if x['clue_count']==6),
        "exit_pattern_usage":exit_usage,
        "exit_pattern_applications":sum(x['applications'] for x in exit_usage.values()),
        "rounds": solver.rounds,
        "seconds": elapsed,
        "method": "Deterministic priority-ordered deductions; no whole-board guessing/backtracking/SAT. Local exhaustive enumeration only in 4x4, 3x5 and 5x3 windows; offline-verified exit patterns are matched, not searched by trial.",
    }
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "log.json").write_text(json.dumps(solver.log, ensure_ascii=False, indent=2), encoding="utf-8")
    report = [
        f"Solved: {solved}",
        f"Unknown cells: {solver.cells.count(-1)}",
        "Difficulty: " + (str(difficulty["score"]) if difficulty else "not assigned (not fully solved)"),
    ]
    if difficulty:
        report += [
            f"Highest level: {difficulty['max_level']} - {difficulty['max_level_name']}",
            f"Applications at highest level: {difficulty['hardest_level_applications']}",
            f"Fraction: {difficulty['fraction']:.1f}",
        ]
    report.append("\nLevel usage:")
    for level in range(1, 7):
        count = solver.level_uses[level]
        report.append(f"  {level}. {LEVEL_NAMES[level]}: {count}")
    (out / "difficulty.txt").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    print(f"Seconds: {elapsed:.3f}")


if __name__ == "__main__":
    main()
