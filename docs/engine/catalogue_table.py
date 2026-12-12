"""Lazy sparse ternary lookup for ordinary catalogue windows (at most 4x4)."""
from collections import defaultdict, Counter, OrderedDict
from functools import lru_cache
import hashlib
import json
import os
import tempfile

P3 = [3**i for i in range(16)]


MEMOS={}
SEED={}
MAX_CODES=8192


class Matcher:
    def __init__(self,entries,key):
        self.entries=tuple(entries)
        self.memo=OrderedDict()
        MEMOS[key]=self.memo
        for item in SEED.pop(key,[])[-MAX_CODES:]:
            if not isinstance(item,list) or len(item)!=2:continue
            code,ids=item
            if type(code) is int and 0<=code<3**16 and isinstance(ids,list) and all(type(i) is int and 0<=i<len(entries) for i in ids):
                self.memo[code]=tuple(ids)

    def __call__(self,code):
        if code in self.memo:
            ids=self.memo[code]
            self.memo.move_to_end(code)
        else:
            digits=[]; remaining=code
            for _ in range(16):
                remaining,digit=divmod(remaining,3);digits.append(digit)
            ids=tuple(i for i,v in enumerate(self.entries) if all(digits[j]==d for j,d in v[-1]))
            self.memo[code]=ids
            if len(self.memo)>MAX_CODES:self.memo.popitem(last=False)
        return tuple(self.entries[i] for i in ids)


CACHE_FORMAT='yinyang-ternary-1'


def cache_digest(tables):
    return hashlib.sha256(json.dumps(tables,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def open_cache(path):
    if not path.exists():return
    try:
        data=json.loads(path.read_text())
        if data.get('format')==CACHE_FORMAT and data['checksum']==cache_digest(data['tables']):
            SEED.update({k:v for k,v in data['tables'].items() if isinstance(v,list)})
            return
    except (ValueError,OSError,TypeError,KeyError,AttributeError):
        pass
    raise ValueError('invalid table cache; choose a new filename or run without --table-cache')


def save_cache(path):
    path.parent.mkdir(exist_ok=True,parents=True)
    tables={**SEED,**{k:list(v.items()) for k,v in MEMOS.items()}}
    data={'format':CACHE_FORMAT,'tables':tables,'checksum':cache_digest(tables)}
    with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False,encoding='utf-8') as f:
        tmp=f.name
        try:
            json.dump(data,f,separators=(',',':'))
            f.close()
            os.replace(tmp,path)
        finally:
            if os.path.exists(tmp):os.unlink(tmp)


@lru_cache(maxsize=8)
def compile_tables(variants):
    """Share compiled lookup tables across boards with the same catalogue."""
    groups = defaultdict(list)
    for colour, vs in enumerate(variants):
        for rank, (cond, goals, bounds, pid, simple) in enumerate(vs):
            lo, hi, left, right = bounds
            h, w = hi-lo+1, right-left+1
            if h > 4 or w > 4:
                return None  # preserve the legacy engine for custom large patterns
            # Unknown/white/black = 0/1/2, row-major within the normalized box.
            mask = tuple(((x-lo)*w+y-left, v+1) for x,y,v in ((0,0,colour),)+cond)
            groups[h,w].append((rank, colour, cond, goals, bounds, pid, simple, mask))
    return {shape: Matcher(entries,hashlib.sha256(repr((shape,entries)).encode()).hexdigest())
            for shape,entries in groups.items()}


class BoardTables:
    def __init__(self, n, m, table):
        self.n,self.m=n,m
        self.table=table
        self.codes={}
        self.windows=[[] for _ in range(n*m)]
        self.dirty=set()
        self.active={}
        for (h,w),lookup in table.items():
            for r in range(n-h+1):
                for c in range(m-w+1):
                    key=h,w,r,c
                    self.codes[key]=0
                    self.dirty.add(key)
                    for i in range(h):
                        for j in range(w):
                            self.windows[(r+i)*m+c+j].append((key, P3[i*w+j]))
    def add(self,u,v):
        for key,power in self.windows[u]:
            self.codes[key] += (v+1)*power
            self.dirty.add(key)
    def refresh(self):
        for key in self.dirty:
            matched=self.table[key[:2]](self.codes[key])
            if matched:self.active[key]=matched
            else:self.active.pop(key,None)
        self.dirty.clear()
    def candidates(self):
        self.refresh()
        for (h,w,r,c),matches in self.active.items():
            for v in matches:
                lo,_,left,_=v[4]
                yield ((r-lo)*self.m+c-left, v[0]), v


def apply_table(s, sizes, batch=False):
    tier=2 if 4 in sizes else 3
    if tier not in s.tables:
        table=compile_tables(tuple(tuple(vs) for vs in s.by_size[tier]))
        s.tables[tier]=None if table is None else BoardTables(s.n,s.m,table)
        if table is not None:
            for u,z in enumerate(s.cells):
                if z>=0:s.tables[tier].add(u,z)
    state=s.tables[tier]
    if state is None:return s.apply_patterns_legacy(sizes)
    counts=Counter(s.cells)
    # Same (anchor, variant) ordering as v4, independent of dirty-set iteration.
    for (u,rank), (_,colour,cond,goals,(lo,hi,left,right),pid,simple,_) in sorted(state.candidates()):
        r,c=divmod(u,s.m)
        if not any(s.cells[(r+x)*s.m+c+y]<0 for x,y,v in goals):continue
        if colour!=s.cells[u] or not all(s.cells[(r+x)*s.m+c+y]==v for x,y,v in cond):
            raise ValueError("table entry failed premise check; discard local table cache")
        witnesses=[]
        if not simple:
            inside=Counter(s.cells[i*s.m+j] for i in range(r+lo,r+hi+1) for j in range(c+left,c+right+1))
            if any(counts[z]<=inside[z] for z in (0,1)):continue
            witnesses=[next(v for v,z in enumerate(s.cells) if z==colour2 and not (r+lo<=v//s.m<=r+hi and c+left<=v%s.m<=c+right)) for colour2 in (0,1)]
        reason={'rule':'catalogue_pattern','pattern':pid,'clue_count':s.pattern_size[pid],
                'premises':[[r+1,c+1,colour]]+[[r+x+1,c+y+1,v] for x,y,v in cond],
                'outside_witnesses':witnesses,'known_premises':witnesses}
        for x,y,v in goals:
            if s.cell((r+x)*s.m+c+y,v,reason):
                counts[-1]-=1;counts[v]+=1
        if not batch:return
