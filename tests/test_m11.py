from baselines.symbolic import SymbolicBaseline
from baselines.calibrated import CalibratedNeural
from baselines.inference import infer
from ccn.types import Query,Relation,PairPrediction,PredictionStatus as S
from experiments.experiment_001_m11 import run

def test_symbolic_derivation():
    m=SymbolicBaseline()
    for row in [(0,1,2),(1,3,4),(2,3,5)]: m.observe(*row)
    assert m.predict_pair(0,4).predicate==5
    assert m.predict_pair(7,7).status==S.UNKNOWN

def test_symbolic_conflict():
    m=SymbolicBaseline()
    m.observe(0,1,2)
    m.observe(0,1,3)
    assert m.predict_pair(0,1).status==S.AMBIGUOUS

def test_calibration_abstains():
    m=CalibratedNeural()
    p=m.predict_pair(0,0)
    m.calibrate([(0,0,(p.predicate+1)%8)],1.)
    assert m.predict_pair(0,0).status==S.UNKNOWN

def test_depth_truncation():
    q=Query((Relation(0,0,3),Relation(0,0,1),Relation(1,0,2),Relation(2,0,3)),0,3)
    assert infer(q,lambda a,b:PairPrediction(0,1.,S.ANSWER),max_depth=2).status==S.BUDGET_EXHAUSTED

def test_continual_smoke():
    import torch
    torch.set_num_threads(1)
    rows=list(run(0,32))
    assert len(rows)==24
    f={r["suite"]:r for r in rows if r["model"]=="Frequency"}
    assert f["old_before"]["accuracy"]==f["old_after"]["accuracy"]==1.
    assert f["forgetting"]["accuracy"]==0.
