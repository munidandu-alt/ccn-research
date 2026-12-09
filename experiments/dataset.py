import random
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from ccn.types import Example, Relation
from experiments.world import ALL_PAIRS, NUM_RELATIONS

TRAIN_ENTITIES = tuple(range(100))
VAL_ENTITIES = tuple(range(100,200))
TEST_ENTITIES = tuple(range(200,300))
DISTRACTOR_START = 10000
NOISE_LEVELS = (0., .05, .10, .20)
DISTRACTOR_LEVELS = (0,4,8,16,32)

@dataclass(frozen=True)
class DatasetSplit:
    train: tuple[Example,...]
    validation: tuple[Example,...]
    test: tuple[Example,...]

def generate_example(world,rng,entity_pool,chain_length=2,distractors=0,predicates=None):
    if chain_length < 2 or distractors < 0 or len(set(entity_pool)) != len(entity_pool) or any(e >= DISTRACTOR_START for e in entity_pool):
        raise ValueError("Invalid example configuration")
    entities = rng.sample(entity_pool,chain_length+1)
    predicates = tuple(rng.randrange(8) for _ in range(chain_length)) if predicates is None else tuple(predicates)
    if len(predicates) != chain_length or any(not 0 <= p < 8 for p in predicates):
        raise ValueError("Invalid predicates")
    premises = [Relation(entities[i],p,entities[i+1]) for i,p in enumerate(predicates)]
    rng.shuffle(premises)
    example = Example(tuple(premises),Relation(entities[0],world.compose_chain(predicates),entities[-1]))
    return add_distractors(example,rng,distractors) if distractors else example

def add_distractors(example,rng,count):
    if count < 0:
        raise ValueError("Negative distractor count")
    premises = list(example.premises)
    occupied = {e for r in premises for e in (r.subject,r.object)}
    anchors = sorted(e for e in occupied if e < DISTRACTOR_START)
    fresh = DISTRACTOR_START
    for _ in range(count):
        while fresh in occupied:
            fresh += 1
        premises.append(Relation(rng.choice(anchors),rng.randrange(8),fresh))
        occupied.add(fresh)
        fresh += 1
    rng.shuffle(premises)
    return replace(example,premises=tuple(premises))

def stratified_examples(world,rng,entity_pool,count,allowed_pairs=ALL_PAIRS):
    pairs = list(allowed_pairs)
    if not pairs or len(set(pairs)) != len(pairs) or count < len(pairs):
        raise ValueError("Invalid stratification")
    rng.shuffle(pairs)
    base, remainder = divmod(count,len(pairs))
    examples = [generate_example(world,rng,entity_pool,predicates=pair) for i,pair in enumerate(pairs) for _ in range(base+int(i<remainder))]
    rng.shuffle(examples)
    return tuple(examples)

def build_standard_split(world,seed,train_count=2000,validation_count=500,test_count=1000):
    return DatasetSplit(*(stratified_examples(world,random.Random(seed+i),pool,n) for i,pool,n in ((101,TRAIN_ENTITIES,train_count),(102,VAL_ENTITIES,validation_count),(103,TEST_ENTITIES,test_count))))

def build_chain_suite(world,seed,count=1000):
    result = {}
    for length in range(2,9):
        rng = random.Random(seed+length)
        result[length] = tuple(generate_example(world,rng,TEST_ENTITIES,length) for _ in range(count))
    return result

def build_distractor_suite(world,seed,count=1000):
    rng = random.Random(seed)
    base = tuple(generate_example(world,rng,TEST_ENTITIES,3) for _ in range(count))
    return {level: tuple(add_distractors(e,random.Random(seed+100000+i),level) for i,e in enumerate(base)) if level else base for level in DISTRACTOR_LEVELS}

def corrupt_labels(examples,noise_rate,seed):
    if not 0 <= noise_rate <= 1:
        raise ValueError("Invalid noise rate")
    rng = random.Random(seed)
    result = list(examples)
    indices = list(range(len(result)))
    rng.shuffle(indices)
    for i in indices[:round(len(result)*noise_rate)]:
        e = result[i]
        p = rng.choice([p for p in range(8) if p != e.target.predicate])
        result[i] = replace(e,target=replace(e.target,predicate=p))
    return tuple(result)

def build_heldout_split(world,seed,heldout_count=8,train_count=2000,validation_count=500,test_count=1000):
    if not 0 < heldout_count < 64:
        raise ValueError("Invalid heldout count")
    heldout = frozenset(random.Random(seed).sample(ALL_PAIRS,heldout_count))
    allowed = tuple(p for p in ALL_PAIRS if p not in heldout)
    split = DatasetSplit(*(stratified_examples(world,random.Random(seed+i),pool,n,pairs) for i,pool,n,pairs in ((201,TRAIN_ENTITIES,train_count,allowed),(202,VAL_ENTITIES,validation_count,allowed),(203,TEST_ENTITIES,test_count,tuple(sorted(heldout))))))
    return split,heldout

def extract_training_pair(example):
    if len(example.premises) != 2:
        raise ValueError("Expected two premises")
    a,b = example.premises
    for x,y in ((a,b),(b,a)):
        if x.subject == example.target.subject and x.object == y.subject and y.object == example.target.object:
            return x.predicate,y.predicate,example.target.predicate
    raise ValueError("Invalid chain")

def pair_distribution(examples):
    return Counter(extract_training_pair(e)[:2] for e in examples)

def entity_ids(examples):
    return {v for e in examples for r in e.premises for v in (r.subject,r.object)}

def count_query_paths(example):
    adjacency = defaultdict(list)
    for r in example.premises:
        adjacency[r.subject].append(r.object)
    def visit(node,seen):
        if node == example.target.object:
            return 1
        return sum(visit(n,seen|{n}) for n in adjacency[node] if n not in seen)
    return visit(example.target.subject,{example.target.subject})
