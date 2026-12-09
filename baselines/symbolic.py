"""Sound finite-domain associativity propagation, conditional on clean observations."""
from ccn.types import PairPrediction, PredictionStatus as S
from baselines.inference import infer

class SymbolicBaseline:
    def __init__(self,num_relations=8):
        self.n=num_relations
        self.observed={}
        self.domains=None
        self.conflict=False

    def observe(self,left,right,target):
        if any(not 0<=x<self.n for x in (left,right,target)):
            raise ValueError("Invalid predicate")
        self.observed.setdefault((left,right),set()).add(target)
        self.domains=None

    def solve(self):
        n=self.n
        d={(a,b):set(range(n)) for a in range(n) for b in range(n)}
        self.conflict=any(len(v)>1 for v in self.observed.values())
        for k,v in self.observed.items():
            d[k]=set(v)
        changed=True
        while changed and not self.conflict:
            changed=False
            for a in range(n):
                for b in range(n):
                    for c in range(n):
                        # Only propagate when both inner products are fixed.
                        if len(d[a,b])!=1 or len(d[b,c])!=1:
                            continue
                        x=next(iter(d[a,b]))
                        y=next(iter(d[b,c]))
                        p,q=(x,c),(a,y)
                        common=d[p]&d[q]
                        if not common:
                            self.conflict=True
                            break
                        if d[p]!=common or d[q]!=common:
                            d[p]=set(common)
                            d[q]=set(common)
                            changed=True
                    if self.conflict: break
                if self.conflict: break
        self.domains=d

    def predict_pair(self,left,right):
        if self.domains is None: self.solve()
        if self.conflict: return PairPrediction(None,0.,S.AMBIGUOUS)
        values=self.domains[left,right]
        if len(values)==1: return PairPrediction(next(iter(values)),1.,S.ANSWER)
        return PairPrediction(None,0.,S.UNKNOWN)

    def predict(self,query):
        return infer(query,self.predict_pair)
