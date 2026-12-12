"""A second SAT implementation checks the CNF bridge against a brute-force oracle."""
from itertools import product
from pathlib import Path
from random import Random
import sys
import z3

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'docs/engine'))
import gate_engine
from board import Board
from browser_cnf import BrowserModel


def valid(s,n,m):
    for r in range(n-1):
        for c in range(m-1):
            i=r*m+c
            if s[i]==s[i+1]==s[i+m]==s[i+m+1]:return False
    for col in 'BW':
        marks={divmod(i,m) for i,z in enumerate(s) if z==col}
        if not marks:return False
        q=[next(iter(marks))];seen=set(q)
        for r,c in q:
            for v in ((r-1,c),(r+1,c),(r,c-1),(r,c+1)):
                if v in marks and v not in seen:seen.add(v);q.append(v)
        if seen!=marks:return False
    return True


class Backend:
    def __init__(self):
        self.s=z3.Solver()
        self.vars={}

    def b(self,k):
        if k not in self.vars:self.vars[k]=z3.Bool(str(k))
        return self.vars[k]

    def add(self,cmd):
        terms=(int(x) for x in cmd.split(',') if x)
        self.s.add(z3.Or(*(self.b(x) if x>0 else z3.Not(self.b(-x)) for x in terms)))

    def check(self,ms,n):
        self.s.set(timeout=max(1,int(ms)))
        z=self.s.check()
        if z==z3.unsat:return 'unsat'
        if z!=z3.sat:return 'unknown'
        mod=self.s.model()
        return ''.join('B' if z3.is_true(mod.eval(self.b(i),model_completion=True)) else 'W' for i in range(1,n+1))


if __name__=='__main__':
    native=gate_engine.Model
    gate_engine.Model=lambda g,dual:BrowserModel(g,dual,Backend)
    rng=Random(39)
    checks=0
    try:
        for n,m in ((2,2),(2,3),(3,3),(3,4)):
            all_complete=[''.join(b) for b in product('BW',repeat=n*m) if valid(b,n,m)]
            if n==m==2:givens=[''.join(v) for v in product('.BW',repeat=n*m)]
            else:
                givens=[]
                for i in range(25):
                    s=rng.choice(all_complete) if i%2 else ''.join(rng.choice('BW') for _ in range(n*m))
                    givens.append(''.join(c if rng.random()<.5 else '.' for c in s))
            for a in givens:
                p=Board(tuple(a[i:i+m] for i in range(0,n*m,m)))
                old=gate_engine.classify(p,gate_engine.Options(5,shortcuts=False))
                want=[s for s in all_complete if all(g=='.' or v==g for g,v in zip(a,s))]
                assert old['status']==('unsat','unique','multiple')[min(2,len(want))],(a,old)
                assert all(''.join(w) in want for w in old['witnesses'])
                checks+=1
    finally:
        gate_engine.Model=native
    print(f'{checks} CNF/uniqueness checks match brute-force enumeration')
