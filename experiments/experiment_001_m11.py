"""Clean structural completion and disjoint-rule continual learning."""
import argparse,csv,random
from pathlib import Path
import torch
from baselines.frequency import FrequencyBaseline
from baselines.neural import NeuralBaseline
from baselines.calibrated import CalibratedNeural
from baselines.symbolic import SymbolicBaseline
from ccn.types import PredictionStatus as S
from experiments.world import HiddenWorld,ALL_PAIRS
from experiments.dataset import stratified_examples,extract_training_pair,TRAIN_ENTITIES,VAL_ENTITIES,TEST_ENTITIES

def triples(world,seed,pairs,count,pool):
    return [extract_training_pair(e) for e in stratified_examples(world,random.Random(seed),pool,count,pairs)]

def evaluate(model,data):
    predictions=[model.predict_pair(a,b) for a,b,c in data]
    correct=sum(p.status==S.ANSWER and p.predicate==row[2] for p,row in zip(predictions,data))
    answered=sum(p.status==S.ANSWER for p in predictions)
    return dict(accuracy=correct/len(data),coverage=answered/len(data),
                selective_accuracy=correct/answered if answered else None,
                unknown=sum(p.status==S.UNKNOWN for p in predictions)/len(data),
                ambiguous=sum(p.status==S.AMBIGUOUS for p in predictions)/len(data))

def run(seed,count):
    world=HiddenWorld(seed)
    pairs=list(ALL_PAIRS)
    random.Random(seed).shuffle(pairs)
    old,new=tuple(pairs[:32]),tuple(pairs[32:])
    seen,held=tuple(pairs[:56]),tuple(pairs[56:])
    factories={"Frequency":FrequencyBaseline,"Symbolic":SymbolicBaseline,
               "Neural-32":lambda:NeuralBaseline(seed=seed),
               "Calibrated-32":lambda:CalibratedNeural(seed=seed)}
    def train(model,data):
        for row in data: model.observe(*row)
    def calibrate(model,data):
        if isinstance(model,CalibratedNeural): model.calibrate(data)
    def data(pairs,offset,n,pool): return triples(world,seed+offset,pairs,n,pool)
    for name,factory in factories.items():
        model=factory()
        train(model,data(seen,101,2000,TRAIN_ENTITIES))
        calibrate(model,data(seen,102,500,VAL_ENTITIES))
        yield dict(seed=seed,model=name,suite="heldout",**evaluate(model,data(held,103,count,TEST_ENTITIES)))
        model=factory()
        train(model,data(old,201,1000,TRAIN_ENTITIES))
        calibrate(model,data(old,202,500,VAL_ENTITIES))
        old_test=data(old,203,count,TEST_ENTITIES)
        new_test=data(new,204,count,TEST_ENTITIES)
        before=evaluate(model,old_test)
        yield dict(seed=seed,model=name,suite="old_before",**before)
        yield dict(seed=seed,model=name,suite="new_before",**evaluate(model,new_test))
        train(model,data(new,205,1000,TRAIN_ENTITIES))
        # Freeze phase-one threshold; no old validation replay.
        after=evaluate(model,old_test)
        yield dict(seed=seed,model=name,suite="old_after",**after)
        yield dict(seed=seed,model=name,suite="new_after",**evaluate(model,new_test))
        yield dict(seed=seed,model=name,suite="forgetting",accuracy=before["accuracy"]-after["accuracy"],coverage=None,selective_accuracy=None,unknown=None,ambiguous=None)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--seeds",type=int,default=10)
    p.add_argument("--test-count",type=int,default=1000)
    p.add_argument("--output",default="results/m11.csv")
    args=p.parse_args()
    if args.seeds<1 or args.test_count<32: p.error("positive seeds and test-count >=32 required")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    rows=[]
    for seed in range(args.seeds):
        for row in run(seed,args.test_count):
            rows.append(row)
            print(row,flush=True)
    path=Path(args.output)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

if __name__=="__main__": main()
