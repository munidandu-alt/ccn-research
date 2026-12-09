"""Bounded exhaustive search over associative binary operations.
Assumption is explicit; no generator imports. A budget counts triple checks
and search nodes. Exhaustion never certifies uniqueness or inconsistency.
"""
from collections import Counter
from ccn.types import PairPrediction, PredictionStatus as S

def structure(rows,n=8):
    t={}; conflict=False
    for a,b,c in rows:
        if (a,b) in t and t[a,b]!=c: conflict=True
        t[a,b]=c
    checked=violations=0
    for a in range(n):
        for b in range(n):
            for c in range(n):
                x,y=t.get((a,b)),t.get((b,c))
                if x is None or y is None or (x,c) not in t or (a,y) not in t: continue
                checked+=1
                violations+=t[x,c]!=t[a,y]
    return ("CONFLICT" if conflict else "VIOLATED" if violations else "CONSISTENT" if checked==n**3 else "UNDETERMINED"),checked,violations

class Exhausted(Exception): pass

class ConstraintBaseline:
    def __init__(self,n=8,budget=20000,majority=False,assume_associative=True):
        self.n=n; self.budget=budget; self.majority=majority
        self.assume_associative=assume_associative
        self.counts=Counter(); self.operations=0; self.cache={}; self.structure_status="UNDETERMINED"; self._structure_cache=None
    def observe(self,a,b,c):
        if any(not 0<=x<self.n for x in (a,b,c)): raise ValueError("Invalid symbol")
        self.counts[a,b,c]+=1; self.cache.clear(); self._structure_cache=None
    def evidence(self):
        rows=[]
        for a in range(self.n):
            for b in range(self.n):
                v=[self.counts[a,b,c] for c in range(self.n)]
                if not max(v): continue
                if self.majority:
                    if v.count(max(v))==1 and max(v)>sum(v)/2: rows.append((a,b,v.index(max(v))))
                else: rows.extend((a,b,c) for c,x in enumerate(v) if x)
        return rows
    def charge(self):
        if self.operations>=self.budget: raise Exhausted
        self.operations+=1
    def propagate(self,d):
        n=self.n
        changed=True
        while changed:
            changed=False
            for a in range(n):
                for b in range(n):
                    for c in range(n):
                        self.charge()
                        if len(d[a,b])!=1 or len(d[b,c])!=1: continue
                        x=next(iter(d[a,b])); y=next(iter(d[b,c]))
                        p,q=(x,c),(a,y)
                        v=d[p]&d[q]
                        if not v: return False
                        if d[p]!=v or d[q]!=v:
                            d[p]=v; d[q]=v; changed=True
        return True
    def witness(self,d):
        self.charge()
        if not self.propagate(d): return False
        choices=[k for k in d if len(d[k])>1]
        if not choices: return True
        k=min(choices,key=lambda k:len(d[k]))
        for v in sorted(d[k]):
            child=d.copy(); child[k]={v}
            if self.witness(child): return True
        return False
    def predict_pair(self,a,b):
        self.operations=0
        if (a,b) in self.cache: return self.cache[a,b]
        rows=self.evidence()
        if self._structure_cache is None:
            self._structure_cache=structure(rows,self.n)
        self.structure_status,_,_=self._structure_cache
        observed={c:self.counts[a,b,c] for c in range(self.n) if self.counts[a,b,c]}
        if observed:
            if self.majority:
                highest=max(observed.values())
                winners=[c for c,count in observed.items() if count==highest]
                if len(winners)==1 and highest>sum(observed.values())/2:
                    p=PairPrediction(winners[0],1.,S.ANSWER)
                else:
                    p=PairPrediction(None,0.,S.AMBIGUOUS)
            elif len(observed)==1:
                p=PairPrediction(next(iter(observed)),1.,S.ANSWER)
            else:
                p=PairPrediction(None,0.,S.INCONSISTENT)
            self.cache[a,b]=p
            return p
        if self.structure_status=="CONFLICT":
            p=PairPrediction(None,0.,S.INCONSISTENT)
            self.cache[a,b]=p
            return p
        known={(x,y):z for x,y,z in rows}
        if not self.assume_associative or self.structure_status=="VIOLATED":
            # Explicit fallback: observed facts only, never apply disproved law.
            return PairPrediction(known.get((a,b)),1. if (a,b) in known else 0.,S.ANSWER if (a,b) in known else S.UNKNOWN)
        d={(x,y):set(range(self.n)) for x in range(self.n) for y in range(self.n)}
        for x,y,z in rows: d[x,y]={z}
        possible=[]
        try:
            if not self.propagate(d):
                p=PairPrediction(None,0.,S.INCONSISTENT)
                self.cache[a,b]=p
                return p
            for v in sorted(d[a,b]):
                child=d.copy(); child[a,b]={v}
                if self.witness(child): possible.append(v)
                if len(possible)>1: break
        except Exhausted:
            return PairPrediction(None,0.,S.BUDGET_EXHAUSTED)
        if not possible:
            p=PairPrediction(None,0.,S.INCONSISTENT)
        elif len(possible)==1:
            p=PairPrediction(possible[0],1.,S.ANSWER)
        else:
            p=PairPrediction(None,0.,S.AMBIGUOUS)
        self.cache[a,b]=p
        return p
