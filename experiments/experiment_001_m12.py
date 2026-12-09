import argparse,csv,random,time,statistics
from pathlib import Path
from collections import defaultdict
import torch
from experiments.worlds_m12 import WORLDS,REGIMES,world,split,observations
from baselines.constraint import ConstraintBaseline,structure
from baselines.continual import EWC,Replay
from baselines.frequency import FrequencyBaseline
from baselines.neural import NeuralBaseline
from ccn.types import PredictionStatus as S

def evaluate(model,rows):
    start=time.perf_counter()
    correct=answered=unknown=ambiguous=inconsistent=exhausted=incomplete=errors=ops=0
    for a,b,c in rows:
        p=model.predict_pair(a,b)
        correct+=p.status==S.ANSWER and p.predicate==c
        answered+=p.status==S.ANSWER
        unknown+=p.status==S.UNKNOWN
        ambiguous+=p.status==S.AMBIGUOUS
        inconsistent+=p.status==S.INCONSISTENT
        exhausted+=p.status==S.BUDGET_EXHAUSTED
        incomplete+=p.status==S.INCOMPLETE
        errors+=p.status==S.ERROR
        ops+=getattr(model,"operations",0)
    n=len(rows)
    return dict(accuracy=correct/n if n else None,coverage=answered/n if n else None,
        selective_accuracy=correct/answered if answered else None,
        unknown=unknown/n if n else None,ambiguous=ambiguous/n if n else None,
        inconsistent=inconsistent/n if n else None,
        exhausted=exhausted/n if n else None,search_operations=ops if isinstance(model,ConstraintBaseline) else None,
        incomplete=incomplete/n if n else None,error=errors/n if n else None,
        evaluation_ms=(time.perf_counter()-start)*1000,test_count=n)

def memory(m):
    if isinstance(m,ConstraintBaseline):
        # Logical payload only, not Python heap size.
        return 32*len(m.counts)+32*len(m.cache)
    return m.memory_bytes()+getattr(m,"optimizer_memory_bytes",lambda:0)()+getattr(m,"extra_bytes",lambda:0)()

def train(m,data):
    start=time.perf_counter()
    for row in data: m.observe(*row)
    return (time.perf_counter()-start)*1000

def run(seed,budget):
    for kind in WORLDS:
        table=world(kind,seed)
        for count in REGIMES:
            seen,held=split(table,seed,count)
            for noise in (0.,.2) if count in (32,56,64) else (0.,):
                data=observations(seen,seed,noise=noise)
                for name,m in [("Frequency",FrequencyBaseline()),("Neural",NeuralBaseline(seed=seed)),
                               ("Constraint-strict",ConstraintBaseline(budget=budget)),
                               ("Constraint-majority",ConstraintBaseline(budget=budget,majority=True)),
                               ("Constraint-no-law",ConstraintBaseline(budget=budget,majority=True,assume_associative=False))]:
                    ms=train(m,data)
                    status,checks,violations=structure(m.evidence() if isinstance(m,ConstraintBaseline) else data)
                    for suite,rows in (("seen",seen),("heldout",held)):
                        result=evaluate(m,rows)
                        yield dict(seed=seed,world=kind,model=name,regime=count,noise=noise,suite=suite,
                            structure=status,structure_checks=checks,violations=violations,
                            train_ms=ms,train_updates=len(data),replayed=0,memory_bytes=memory(m),**result)
        old,new=split(table,seed,32)
        for name,m in [("Frequency",FrequencyBaseline()),("Neural",NeuralBaseline(seed=seed)),
                       ("Constraint-majority",ConstraintBaseline(budget=budget,majority=True)),
                       ("EWC-online",EWC(seed=seed)),("Replay-16",Replay(seed=seed,capacity=16)),
                       ("Replay-64",Replay(seed=seed,capacity=64))]:
            for phase,rows in ((1,old),(2,new)):
                data=observations(rows,seed+phase,repeats=32)
                ms=train(m,data)
                if phase==1 and hasattr(m,"consolidate"): m.consolidate()
                for label,test in (("old",old),("new",new)):
                    result=evaluate(m,test)
                    yield dict(seed=seed,world=kind,model=name,regime=32,noise=0.,suite=f"phase{phase}_{label}",
                        structure=None,structure_checks=None,violations=None,train_ms=ms,
                        train_updates=getattr(m,"updates",phase*len(data)),replayed=getattr(m,"replayed",0),
                        memory_bytes=memory(m),**result)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--seeds",type=int,default=10)
    p.add_argument("--budget",type=int,default=20000)
    p.add_argument("--output",default="results/m12.csv")
    args=p.parse_args()
    if args.seeds<1 or args.budget<1: p.error("positive seeds and budget required")
    torch.set_num_threads(1); torch.use_deterministic_algorithms(True)
    path=Path(args.output); path.parent.mkdir(parents=True,exist_ok=True)
    groups=defaultdict(list)
    with path.open("w",newline="") as f:
        writer=None
        for seed in range(args.seeds):
            for row in run(seed,args.budget):
                if writer is None:
                    writer=csv.DictWriter(f,fieldnames=list(row)); writer.writeheader()
                writer.writerow(row)
                groups[tuple(row[k] for k in ("world","model","regime","noise","suite"))].append(row)
            f.flush(); print(f"Completed seed {seed}",flush=True)
    summary=path.with_name(path.stem+"_summary.csv")
    with summary.open("w",newline="") as f:
        fields=["world","model","regime","noise","suite","metric","mean","std","seeds"]
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader()
        for key,rows in groups.items():
            for metric in ("accuracy","coverage","selective_accuracy","unknown","ambiguous","inconsistent","exhausted","incomplete","error","search_operations","evaluation_ms","train_ms","train_updates","replayed","memory_bytes"):
                values=[r[metric] for r in rows if r[metric] is not None]
                if values: w.writerow(dict(zip(fields[:5],key),metric=metric,mean=statistics.mean(values),std=statistics.stdev(values) if len(values)>1 else None,seeds=len(values)))

if __name__=="__main__": main()
