import argparse
import csv
import statistics
import time
from collections import defaultdict
from pathlib import Path
import torch
from ccn.types import PredictionStatus as S
from baselines.frequency import FrequencyBaseline
from baselines.neural import NeuralBaseline
from experiments.world import HiddenWorld
from experiments.dataset import (NOISE_LEVELS,build_standard_split,build_chain_suite,build_distractor_suite,build_heldout_split,corrupt_labels,extract_training_pair)

def model_factories(seed):
    return {"Frequency":FrequencyBaseline,**{f"Neural-{h}":lambda h=h:NeuralBaseline(hidden=h,seed=seed) for h in (16,32,64)}}

def train(model,examples):
    start = time.perf_counter()
    for e in examples:
        model.observe(*extract_training_pair(e))
    return time.perf_counter()-start

def evaluate(model,examples):
    if not examples:
        raise ValueError("Empty dataset")
    correct = operations = 0
    counts = defaultdict(int)
    start = time.perf_counter()
    for e in examples:
        p = model.predict(e.to_query())
        counts[p.status] += 1
        operations += p.operations
        correct += int(p.status==S.ANSWER and p.predicate==e.target.predicate)
    elapsed = time.perf_counter()-start
    n = len(examples)
    answered = counts[S.ANSWER]
    return dict(examples=n,accuracy=correct/n,coverage=answered/n,selective_accuracy=correct/answered if answered else None,unknown_rate=counts[S.UNKNOWN]/n,ambiguous_rate=counts[S.AMBIGUOUS]/n,budget_exhaustion_rate=counts[S.BUDGET_EXHAUSTED]/n,mean_graph_operations=operations/n,mean_latency_ms=elapsed*1000/n,state_count=model.state_count(),state_memory_bytes=model.memory_bytes(),optimizer_memory_bytes=model.optimizer_memory_bytes() if hasattr(model,"optimizer_memory_bytes") else 0)

def run_seed(seed,count):
    world = HiddenWorld(seed)
    standard = build_standard_split(world,seed,test_count=count)
    chains = build_chain_suite(world,seed+1000,count)
    distractors = build_distractor_suite(world,seed+2000,count)
    heldout,pairs = build_heldout_split(world,seed+3000,test_count=count)
    noise = {r:corrupt_labels(standard.train,r,seed+4000) for r in NOISE_LEVELS}
    rows = []
    print(f"Seed {seed}: held-out pairs {sorted(pairs)}")
    def record(name,suite,model,examples,seconds):
        metrics = evaluate(model,examples)
        rows.append(dict(seed=seed,model=name,suite=suite,training_seconds=seconds,**metrics))
        print(f"{seed} {name} {suite}: accuracy={metrics['accuracy']:.3f} coverage={metrics['coverage']:.3f}")
    for name,factory in model_factories(seed).items():
        model = factory()
        seconds = train(model,standard.train)
        record(name,"validation_clean",model,standard.validation,seconds)
        record(name,"A_unseen_entities",model,standard.test,seconds)
        for length,examples in chains.items():
            record(name,f"B_chain_{length}",model,examples,seconds)
        for level,examples in distractors.items():
            record(name,f"C_distractors_{level}",model,examples,seconds)
        for rate,examples in noise.items():
            model = factory()
            seconds = train(model,examples)
            record(name,f"D_noise_{int(rate*100)}",model,standard.test,seconds)
        model = factory()
        seconds = train(model,heldout.train)
        record(name,"validation_heldout_training",model,heldout.validation,seconds)
        record(name,"E_unseen_pairs",model,heldout.test,seconds)
    return rows

def aggregate_results(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["model"],row["suite"]].append(row)
    metrics = ("accuracy","coverage","selective_accuracy","unknown_rate","ambiguous_rate","budget_exhaustion_rate","mean_graph_operations","mean_latency_ms","training_seconds","state_memory_bytes","optimizer_memory_bytes")
    result = []
    for (model,suite),group in sorted(groups.items()):
        row = dict(model=model,suite=suite,seeds=len(group))
        for metric in metrics:
            values = [r[metric] for r in group if r[metric] is not None]
            row[metric+"_mean"] = statistics.mean(values) if values else None
            row[metric+"_std"] = statistics.stdev(values) if len(values)>1 else None
        result.append(row)
    return result

def write_csv(path,rows):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("w",newline="",encoding="utf-8") as f:
        writer = csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds",type=int,default=1)
    parser.add_argument("--test-count",type=int,default=1000)
    parser.add_argument("--output",default="results/experiment_001.csv")
    args = parser.parse_args()
    if args.seeds<1 or args.test_count<64:
        parser.error("Require positive seeds and test-count >= 64")
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    print(f"PyTorch {torch.__version__}; CPU")
    rows = []
    for seed in range(args.seeds):
        rows.extend(run_seed(seed,args.test_count))
    output = Path(args.output)
    write_csv(output,rows)
    write_csv(output.with_name(output.stem+"_summary.csv"),aggregate_results(rows))

if __name__=="__main__":
    main()
