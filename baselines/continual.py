"""Online EWC and bounded reservoir replay; CPU only."""
import random
import torch
import torch.nn.functional as F
from baselines.neural import NeuralBaseline

class EWC(NeuralBaseline):
    def __init__(self,*args,strength=100.,**kwargs):
        super().__init__(*args,**kwargs)
        self.strength=strength
        self.anchor=None
        self.fisher=[torch.zeros_like(p) for p in self.parameters()]
        self.samples=0; self.updates=0
    def observe(self,a,b,c):
        self.train()
        loss=F.cross_entropy(self(self._tensor(a),self._tensor(b)),self._tensor(c))
        self.optimizer.zero_grad(set_to_none=True)
        if self.anchor is None:
            loss.backward()
            for f,p in zip(self.fisher,self.parameters()): f.add_(p.grad.detach().square())
            self.samples+=1
        else:
            penalty=sum((f*(p-q).square()).sum() for f,p,q in zip(self.fisher,self.parameters(),self.anchor))
            (loss+self.strength*penalty/2).backward()
        self.optimizer.step(); self.updates+=1
    def consolidate(self):
        self.anchor=[p.detach().clone() for p in self.parameters()]
        for f in self.fisher: f.div_(max(1,self.samples))
    def extra_bytes(self):
        return sum(t.numel()*t.element_size() for t in self.fisher+(self.anchor or []))

class Replay(NeuralBaseline):
    def __init__(self,*args,capacity=32,replay_per_step=1,seed=42,**kwargs):
        super().__init__(*args,seed=seed,**kwargs)
        self.capacity=capacity; self.replay_per_step=replay_per_step
        self.buffer=[]; self.seen=0; self.replayed=0; self.updates=0
        self.phase2=False; self.rng=random.Random(seed)
    def consolidate(self): self.phase2=True
    def observe(self,a,b,c):
        super().observe(a,b,c); self.updates+=1
        if self.phase2:
            for row in self.rng.sample(self.buffer,min(self.replay_per_step,len(self.buffer))):
                super().observe(*row); self.replayed+=1; self.updates+=1
        else:
            self.seen+=1
            if len(self.buffer)<self.capacity: self.buffer.append((a,b,c))
            else:
                i=self.rng.randrange(self.seen)
                if i<self.capacity: self.buffer[i]=(a,b,c)
    def extra_bytes(self): return 24*len(self.buffer)
