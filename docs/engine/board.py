"""Board I/O and direct, SAT-free witness verification."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Board:
    rows: tuple[str, ...]

    def __post_init__(self):
        n=len(self.rows)
        if not 2<=n<=40 or not 2<=len(self.rows[0])<=40:
            raise ValueError("盘面需要 2～40 行、2～40 列")
        m=len(self.rows[0])
        if any(len(r)!=m or set(r)-set("BW.") for r in self.rows):
            raise ValueError("各行等长，只能使用 B、W 和 .")

    @property
    def n(self):return len(self.rows)

    @property
    def m(self):return len(self.rows[0])

    @property
    def flat(self):return ''.join(self.rows)

    def format(self):
        return f'{self.n} {self.m}\n'+'\n'.join(self.rows)+'\n'

    @classmethod
    def parse(cls,text):
        lines=[s.strip() for s in text.lstrip('\ufeff').splitlines() if s.strip()]
        if not lines:raise ValueError('空文件')
        header=lines[0].split()
        if len(header)==2 and all(s.isdecimal() for s in header):
            n,m=map(int,header)
            data=cls(tuple(lines[1:]))
            if (data.n,data.m)!=(n,m):raise ValueError('首行尺寸与实际不符')
            return data
        return cls(tuple(lines))

    @classmethod
    def read(cls,p):return cls.parse(Path(p).read_text(encoding='utf-8-sig'))


class Geometry:
    def __init__(self,board):
        self.n,self.m=board.n,board.m
        self.N=self.n*self.m
        self.givens=board.flat
        self.free=[i for i,z in enumerate(self.givens) if z=='.']
        self.first_given={z:self.givens.find(z) for z in 'WB'}
        self.adj=[[] for _ in range(self.N)]
        self.blocks=[]
        self.around=[[] for _ in range(self.N)]
        self.dual=[]
        self.F=(self.n-1)*(self.m-1)
        def f(r,c):return r*(self.m-1)+c
        for r in range(self.n):
            for c in range(self.m):
                u=r*self.m+c
                if r+1<self.n:
                    v=u+self.m
                    self.adj[u].append(v);self.adj[v].append(u)
                    if 0<c<self.m-1:self.dual.append((f(r,c-1),f(r,c),u,v))
                if c+1<self.m:
                    v=u+1
                    self.adj[u].append(v);self.adj[v].append(u)
                    if 0<r<self.n-1:self.dual.append((f(r-1,c),f(r,c),u,v))
                if r+1<self.n and c+1<self.m:
                    b=(u,u+1,u+self.m,u+self.m+1)
                    self.blocks.append(b)
                    for i in b:self.around[i].append(b)
        self.rim=(list(range(self.m))+[r*self.m+self.m-1 for r in range(1,self.n)]
                  +[self.N-self.m+c for c in range(self.m-2,-1,-1)]
                  +[r*self.m for r in range(self.n-2,0,-1)])

    def row_strings(self,flat):
        return [flat[i:i+self.m] for i in range(0,self.N,self.m)]

    @staticmethod
    def bad_quad(a,b,c,d):
        # Checkerboard is also impossible when both colours must connect.
        return a==b==c==d or (a==d and b==c)

    def components(self,flat,col,partial=False):
        mask=[v==col or (partial and v=='.') for v in flat]
        ans=[]
        for u in range(self.N):
            if not mask[u]:continue
            q=[u];mask[u]=False
            for v in q:
                for w in self.adj[v]:
                    if mask[w]:mask[w]=False;q.append(w)
            ans.append(q)
        return ans

    def validate(self,flat):
        if len(flat)!=self.N or set(flat)-{'W','B'}:return False
        if any(x!='.' and x!=y for x,y in zip(self.givens,flat)):return False
        if any(self.bad_quad(flat[a],flat[b],flat[c],flat[d]) for a,b,c,d in self.blocks):return False
        return all(len(self.components(flat,z))==1 for z in 'WB')

    def quick_impossible(self):
        a=self.givens
        if any('.' not in (a[i],a[j],a[k],a[l]) and self.bad_quad(a[i],a[j],a[k],a[l]) for i,j,k,l in self.blocks):
            return '给定已造成不合法的 2×2'
        for z in 'WB':
            marked=sum(v==z for v in a)
            if marked and not any(sum(a[i]==z for i in part)==marked for part in self.components(a,z,partial=True)):
                return f'{z} 色给定被相反色隔断'
        return None
