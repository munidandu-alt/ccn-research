import math
import torch
from ccn.types import PairPrediction, PredictionStatus as S
from baselines.inference import infer

class FrequencyBaseline:
    def __init__(self,num_relations=8,alpha=1.,min_support=1,min_margin=0.):
        if num_relations<2 or not math.isfinite(alpha) or alpha<0 or min_support<1 or not 0<=min_margin<=1:
            raise ValueError("Invalid configuration")
        self.num_relations,self.alpha,self.min_support,self.min_margin = num_relations,alpha,min_support,min_margin
        self.counts = torch.zeros((num_relations,)*3,dtype=torch.int64,device="cpu")

    def _validate_predicate(self,p):
        if not 0<=p<self.num_relations:
            raise ValueError("Invalid predicate")

    def observe(self,left,right,target):
        for p in (left,right,target):
            self._validate_predicate(p)
        self.counts[left,right,target] += 1

    def predict_pair(self,left,right):
        for p in (left,right):
            self._validate_predicate(p)
        counts = self.counts[left,right]
        total = int(counts.sum().item())
        if total<self.min_support:
            return PairPrediction(None,0.,S.UNKNOWN)
        values,indices = torch.sort(counts,descending=True)
        first,second = int(values[0]),int(values[1])
        if first==second or (first-second)/total<self.min_margin:
            return PairPrediction(None,0.,S.AMBIGUOUS)
        return PairPrediction(int(indices[0]),(first+self.alpha)/(total+self.num_relations*self.alpha),S.ANSWER)

    def predict(self,query):
        return infer(query,self.predict_pair)

    def memory_bytes(self):
        return self.counts.numel() * self.counts.element_size()

    def state_count(self):
        return self.counts.numel()
