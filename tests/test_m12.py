import pytest
import torch
from experiments.worlds_m12 import WORLDS,REGIMES,world,split,observations
from baselines.constraint import ConstraintBaseline,structure
from baselines.continual import EWC,Replay
from ccn.types import PredictionStatus as S

@pytest.mark.parametrize("kind",WORLDS)
def test_world(kind):
    t=world(kind,42)
    assert len(t)==64 and set(t.values())<=set(range(8))
    assert t==world(kind,42)
    status,checks,v=structure([(*k,x) for k,x in t.items()])
    assert checks==512
    assert (v>0)==(kind=="R")
    assert status==("VIOLATED" if kind=="R" else "CONSISTENT")

@pytest.mark.parametrize("count",REGIMES)
def test_split(count):
    a,b=split(world("D4",0),0,count)
    assert len(a)==count and len(b)==64-count
    assert not set(a)&set(b)
    assert set(a)==set(split(world("D4",0),0,64)[0][:count])

@pytest.mark.parametrize("kind",WORLDS)
@pytest.mark.parametrize("count",REGIMES)
@pytest.mark.parametrize("majority",[False,True])
@pytest.mark.parametrize("seed",range(10))
def test_every_observed_pair_answers_directly_at_every_regime(kind,count,majority,seed):
    table=world(kind,seed)
    seen,_=split(table,seed,count)
    m=ConstraintBaseline(budget=1,majority=majority)
    for row in observations(seen,seed): m.observe(*row)
    for a,b,c in seen:
        p=m.predict_pair(a,b)
        assert p.status==S.ANSWER
        assert p.predicate==c
        assert m.operations==0

def test_solver_unique():
    m=ConstraintBaseline(n=2,budget=10000)
    for row in [(0,0,0),(0,1,1),(1,0,1),(1,1,0)]: m.observe(*row)
    assert m.predict_pair(1,1).predicate==0

def test_solver_ambiguous_and_budget():
    assert ConstraintBaseline(n=2,budget=10000).predict_pair(0,0).status==S.AMBIGUOUS
    m=ConstraintBaseline(budget=1)
    assert m.predict_pair(0,0).status==S.BUDGET_EXHAUSTED
    assert m.operations==1

def test_inconsistent_is_distinct_from_ambiguous_and_budget_exhausted():
    assert ConstraintBaseline(n=2,budget=10000).predict_pair(0,0).status==S.AMBIGUOUS
    inconsistent=ConstraintBaseline(n=2,budget=10000)
    inconsistent.observe(0,0,0)
    inconsistent.observe(0,0,1)
    assert inconsistent.predict_pair(0,0).status==S.INCONSISTENT
    assert inconsistent.predict_pair(0,1).status==S.INCONSISTENT
    exhausted=ConstraintBaseline(budget=1)
    assert exhausted.predict_pair(0,0).status==S.BUDGET_EXHAUSTED

def test_noise_and_conflict():
    a=ConstraintBaseline(n=2); b=ConstraintBaseline(n=2,majority=True,assume_associative=False)
    for m in (a,b):
        for row in [(0,0,0),(0,0,0),(0,0,1)]: m.observe(*row)
    assert a.predict_pair(0,0).status==S.INCONSISTENT
    assert b.predict_pair(0,0).predicate==0

def test_random_fallback():
    m=ConstraintBaseline()
    t=world("R",0)
    for k,v in t.items(): m.observe(*k,v)
    assert m.predict_pair(0,0).predicate==t[0,0]
    assert m.structure_status=="VIOLATED"

def test_ewc_state():
    m=EWC(seed=0)
    for _ in range(20): m.observe(0,0,0)
    m.consolidate()
    assert m.extra_bytes()==2*m.memory_bytes()
    anchor=[p.clone() for p in m.anchor]
    m.observe(1,1,1)
    assert all(torch.equal(a,b) for a,b in zip(anchor,m.anchor))
    assert m.updates==21

def test_replay_budget():
    m=Replay(seed=0,capacity=4,replay_per_step=2)
    for _ in range(20): m.observe(0,0,0)
    m.consolidate()
    for _ in range(5): m.observe(1,1,1)
    assert len(m.buffer)==4 and m.replayed==10 and m.updates==35
    assert all(row==(0,0,0) for row in m.buffer)

def test_retention_measurement():
    for m in (EWC(seed=0),Replay(seed=0,capacity=4)):
        for _ in range(80): m.observe(0,0,0)
        assert m.predict_pair(0,0).predicate==0
        m.consolidate()
        for _ in range(20): m.observe(1,1,1)
        # Retention is measured, not guaranteed by either algorithm.
        assert m.predict_pair(0,0).confidence>=0
