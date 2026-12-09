import torch
import torch.nn as nn
import torch.nn.functional as F
from ccn.types import PairPrediction, PredictionStatus as S
from baselines.inference import infer

class NeuralBaseline(nn.Module):
    def __init__(self,num_relations=8,hidden=32,learning_rate=.01,confidence_threshold=0.,ambiguity_margin=0.,seed=42):
        super().__init__()
        if num_relations<2 or hidden<1 or not 0<=confidence_threshold<=1 or not 0<=ambiguity_margin<=1:
            raise ValueError("Invalid configuration")
        self.num_relations = num_relations
        self.confidence_threshold = confidence_threshold
        self.ambiguity_margin = ambiguity_margin
        with torch.random.fork_rng(devices=[]):
            torch.manual_seed(seed)
            self.network = nn.Sequential(nn.Linear(2*num_relations,hidden,device="cpu"),nn.ReLU(),nn.Linear(hidden,num_relations,device="cpu"))
        self.optimizer = torch.optim.Adam(self.parameters(),lr=learning_rate)

    def _tensor(self,p):
        if not 0<=p<self.num_relations:
            raise ValueError("Invalid predicate")
        return torch.tensor([p],dtype=torch.long,device="cpu")

    def forward(self,left,right):
        return self.network(torch.cat([F.one_hot(left,self.num_relations).float(),F.one_hot(right,self.num_relations).float()],dim=-1))

    def observe(self,left,right,target):
        self.train()
        loss = F.cross_entropy(self(self._tensor(left),self._tensor(right)),self._tensor(target))
        self.optimizer.zero_grad(set_to_none=True)
        loss.backward()
        self.optimizer.step()
        return float(loss.item())

    @torch.no_grad()
    def predict_pair(self,left,right):
        self.eval()
        values,indices = torch.topk(self(self._tensor(left),self._tensor(right)).softmax(dim=-1)[0],2)
        confidence = float(values[0])
        if confidence<self.confidence_threshold:
            return PairPrediction(None,confidence,S.UNKNOWN)
        if float(values[0]-values[1])<=self.ambiguity_margin:
            return PairPrediction(None,confidence,S.AMBIGUOUS)
        return PairPrediction(int(indices[0]),confidence,S.ANSWER)

    def predict(self,query):
        return infer(query,self.predict_pair)

    def state_count(self):
        return sum(p.numel() for p in self.parameters())

    def memory_bytes(self):
        return sum(p.numel() * p.element_size() for p in self.parameters())

    def optimizer_memory_bytes(self):
        return sum(v.numel() * v.element_size() for state in self.optimizer.state.values() for v in state.values() if isinstance(v,torch.Tensor))
