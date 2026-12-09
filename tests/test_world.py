import ast
import random
from pathlib import Path
import pytest
from experiments.world import HiddenWorld, ALL_PAIRS
from experiments.dataset import *

@pytest.fixture(scope="module")
def world():
    return HiddenWorld(42)

@pytest.fixture(scope="module")
def split(world):
    return build_standard_split(world,42)

@pytest.mark.parametrize("seed",[0,1,42])
def test_algebra(seed):
    w = HiddenWorld(seed)
    for a,b in ALL_PAIRS:
        assert 0 <= w.compose(a,b) < 8
        for c in range(8):
            assert w.compose(w.compose(a,b),c)==w.compose(a,w.compose(b,c))
    for a in range(8):
        assert w.compose(a,w.identity())==w.compose(w.identity(),a)==a
        assert w.compose(a,w.inverse(a))==w.compose(w.inverse(a),a)==w.identity()
    assert any(w.compose(a,b)!=w.compose(b,a) for a,b in ALL_PAIRS)

def test_reproducibility(world,split):
    assert split==build_standard_split(HiddenWorld(42),42)
    assert any(world.compose(a,b)!=HiddenWorld(43).compose(a,b) for a,b in ALL_PAIRS)

def test_stratification_and_isolation(split):
    for examples,pool,n,lo,hi in ((split.train,TRAIN_ENTITIES,2000,31,32),(split.validation,VAL_ENTITIES,500,7,8),(split.test,TEST_ENTITIES,1000,15,16)):
        counts = pair_distribution(examples)
        assert len(examples)==n and len(counts)==64
        assert min(counts.values())==lo and max(counts.values())==hi
        assert entity_ids(examples).issubset(pool)
    assert entity_ids(split.train).isdisjoint(entity_ids(split.validation))
    assert entity_ids(split.train).isdisjoint(entity_ids(split.test))
    assert entity_ids(split.validation).isdisjoint(entity_ids(split.test))

@pytest.mark.parametrize("level",DISTRACTOR_LEVELS)
def test_distractors(world,level):
    rng = random.Random(42)
    for _ in range(100):
        e = generate_example(world,rng,TEST_ENTITIES,3,level)
        assert count_query_paths(e)==1
        assert len(e.premises)==3+level
        assert len({r.object for r in e.premises if r.object>=10000})==level

def test_paired_distractors(world):
    suites = build_distractor_suite(world,42,20)
    for level,examples in suites.items():
        for base,e in zip(suites[0],examples):
            assert base.target==e.target
            assert set(base.premises).issubset(e.premises)
            assert len(e.premises)==3+level
            assert count_query_paths(e)==1

def test_chains(world):
    suites = build_chain_suite(world,42,20)
    assert set(suites)==set(range(2,9))
    for length,examples in suites.items():
        for e in examples:
            assert len(e.premises)==length and count_query_paths(e)==1
            assert entity_ids([e]).issubset(TEST_ENTITIES)

def test_noise(split):
    previous = set()
    original = tuple(split.train)
    for rate in NOISE_LEVELS:
        noisy = corrupt_labels(split.train,rate,42)
        changed = {i for i,(a,b) in enumerate(zip(original,noisy)) if a.target!=b.target}
        assert len(changed)==round(len(original)*rate)
        assert previous.issubset(changed)
        assert all(a.premises==b.premises and a.target.subject==b.target.subject and a.target.object==b.target.object for a,b in zip(original,noisy))
        previous = changed
    assert split.train==original

def test_heldout(world):
    split,pairs = build_heldout_split(world,42)
    assert len(pairs)==8
    for examples in (split.train,split.validation):
        observed = set(pair_distribution(examples))
        assert len(observed)==56 and observed.isdisjoint(pairs)
    assert set(pair_distribution(split.test))==pairs

def test_query_no_target(split):
    e = split.train[0]
    q = e.to_query()
    assert not hasattr(q,"target")
    assert (q.subject,q.object)==(e.target.subject,e.target.object)

def test_import_isolation():
    root = Path(__file__).resolve().parents[1]
    for package in ("ccn","baselines"):
        for path in (root/package).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = [a.name for a in node.names] if isinstance(node,ast.Import) else [node.module or ""] if isinstance(node,ast.ImportFrom) else []
                assert all(n.split(".")[0]!="experiments" for n in names),str(path)
