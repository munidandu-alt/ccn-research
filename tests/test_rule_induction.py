import pytest
import torch
from ccn.types import Relation, Query, PairPrediction, PredictionStatus as S
from ccn.plasticity import EdgeState
from baselines.frequency import FrequencyBaseline
from baselines.neural import NeuralBaseline
from baselines.inference import infer
from experiments.world import HiddenWorld
from experiments.dataset import build_standard_split,build_heldout_split,build_chain_suite,extract_training_pair

@pytest.fixture(scope="module")
def trained():
    w = HiddenWorld(42)
    split = build_standard_split(w,42)
    model = FrequencyBaseline()
    for e in split.train:
        model.observe(*extract_training_pair(e))
    return model,split

def test_frequency_status():
    m = FrequencyBaseline()
    assert m.predict_pair(0,1).status==S.UNKNOWN
    m.observe(0,1,2)
    m.observe(0,1,3)
    assert m.predict_pair(0,1).status==S.AMBIGUOUS
    for _ in range(20):
        m.observe(0,1,2)
    p = m.predict_pair(0,1)
    assert p.status==S.ANSWER and p.predicate==2 and p.confidence>.5
    assert m.state_count()==512 and m.memory_bytes()==4096
    before = m.counts.clone()
    m.predict_pair(0,1)
    assert torch.equal(before,m.counts)

def test_support_margin_noise():
    m = FrequencyBaseline(min_support=3)
    m.observe(0,1,2)
    assert m.predict_pair(0,1).status==S.UNKNOWN
    m = FrequencyBaseline(min_margin=.2)
    for _ in range(6): m.observe(0,1,2)
    for _ in range(5): m.observe(0,1,3)
    assert m.predict_pair(0,1).status==S.AMBIGUOUS
    m = FrequencyBaseline()
    for _ in range(80): m.observe(0,1,2)
    for _ in range(20): m.observe(0,1,3)
    assert m.predict_pair(0,1).predicate==2

def query(*edges,end=12):
    return Query(tuple(Relation(*r) for r in edges),10,end)

def test_paths():
    m = FrequencyBaseline()
    q = query((10,0,11),(11,1,12))
    assert m.predict(q).status==S.UNKNOWN
    m.observe(0,1,2)
    assert m.predict(q).predicate==2
    m.observe(2,3,4)
    p = m.predict(query((12,3,13),(10,0,11),(11,1,12),end=13))
    assert p.predicate==4 and p.proof==(1,2,0)
    assert m.predict(query((10,0,11))).status==S.UNKNOWN
    p = infer(q,m.predict_pair,operation_budget=1)
    assert p.status==S.BUDGET_EXHAUSTED and p.operations<=1
    m.observe(0,1,3)
    assert m.predict(q).status==S.AMBIGUOUS

def test_inconsistent_pair_status_propagates_through_inference():
    q = query((10,0,11),(11,1,12))
    p = infer(q,lambda a,b:PairPrediction(None,0.,S.INCONSISTENT))
    assert p.status==S.INCONSISTENT

def test_conflicts():
    m = FrequencyBaseline()
    m.observe(0,1,2)
    q = query((10,0,11),(11,1,13),(10,3,12),(12,4,13),end=13)
    assert m.predict(q).status==S.UNKNOWN
    m.observe(3,4,2)
    assert m.predict(q).predicate==2
    m.observe(3,4,5)
    assert m.predict(q).status==S.AMBIGUOUS
    m.observe(3,4,5)
    assert m.predict(q).status==S.AMBIGUOUS

def test_irrelevant_ambiguity():
    m = FrequencyBaseline()
    m.observe(0,1,2)
    m.observe(0,3,4)
    m.observe(0,3,5)
    assert m.predict(query((10,0,11),(11,1,12),(11,3,10000))).predicate==2

def test_clean_and_long_chains(trained):
    m,split = trained
    for examples in [split.test,*build_chain_suite(HiddenWorld(42),123,50).values()]:
        for e in examples:
            p = m.predict(e.to_query())
            assert p.status==S.ANSWER and p.predicate==e.target.predicate

def test_heldout_unknown():
    split,pairs = build_heldout_split(HiddenWorld(42),42)
    m = FrequencyBaseline()
    for e in split.train: m.observe(*extract_training_pair(e))
    for a,b in pairs: assert m.predict_pair(a,b).status==S.UNKNOWN
    for e in split.test: assert m.predict(e.to_query()).status==S.UNKNOWN

@pytest.mark.parametrize("hidden,expected",[(16,408),(32,808),(64,1608)])
def test_neural_size(hidden,expected):
    m = NeuralBaseline(hidden=hidden)
    assert m.state_count()==expected
    assert m.memory_bytes()==expected*4
    assert all(p.device.type=="cpu" for p in m.parameters())

def test_neural_learning():
    m = NeuralBaseline(hidden=16,seed=42)
    other = NeuralBaseline(hidden=16,seed=42)
    before = [p.detach().clone() for p in m.parameters()]
    assert all(torch.equal(a,b) for a,b in zip(before,other.parameters()))
    for _ in range(100): m.observe(0,1,2)
    assert any(not torch.equal(a,b) for a,b in zip(before,m.parameters()))
    after = [p.detach().clone() for p in m.parameters()]
    p = m.predict_pair(0,1)
    assert p.status==S.ANSWER and p.predicate==2
    assert all(torch.equal(a,b) for a,b in zip(after,m.parameters()))
    assert m.optimizer_memory_bytes()>0
    assert NeuralBaseline(confidence_threshold=1.).predict_pair(0,1).status==S.UNKNOWN

def test_coactivation():
    e = EdgeState()
    e.record_activity(.8,.5)
    assert e.eligibility==pytest.approx(.4)
    e.record_activity(.8,.5)
    assert e.eligibility==pytest.approx(.76)
    e.record_activity(0,1)
    assert e.eligibility==pytest.approx(.684)

@pytest.mark.parametrize("reward,expected",[(1,.58),(-1,.42),(0,.5)])
def test_reward(reward,expected):
    e = EdgeState(weight=.5,eligibility=.8)
    e.adapt(reward,.1)
    assert e.weight==pytest.approx(expected)

def test_clipping_reset_disabled():
    e = EdgeState(weight=.99,eligibility=1.)
    e.adapt(1.,1.)
    assert e.weight==1.
    e.adapt(-1.,2.)
    assert e.weight==0.
    e.reset_episode()
    assert e.eligibility==0.
    e = EdgeState(weight=.5,eligibility=.8,enabled=False)
    e.record_activity(1,1)
    e.adapt(1,.1)
    assert e.weight==.5 and e.eligibility==.8

def test_invalid_plasticity():
    e = EdgeState()
    with pytest.raises(ValueError): e.record_activity(1.5,.5)
    with pytest.raises(ValueError): e.adapt(2.)
