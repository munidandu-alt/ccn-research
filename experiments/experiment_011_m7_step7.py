"""Registered M7 Step 7. Holdout is loaded once by --run-step7 only."""
from __future__ import annotations

import argparse
import contextlib
import csv
import gzip
import hashlib
import itertools
import json
import math
import os
import platform
import random
import subprocess
import time
from pathlib import Path

import numpy as np
import z3

from experiments.m7_acceptance import acceptance_test
from experiments.m7_comparators import flat_n_par
from experiments.m7_constants import (
    CANDIDATE_COUNT, EVENT_IDS, RESULTS_ROOT, SMOKE_PURPOSE, derive_seed,
)
from experiments.m7_data import DatasetLoader, SourceBlock, sample_training_blocks
from experiments.m7_encoder import EncodedBlock, encode_sample
from experiments.m7_evaluator import evaluate_population_arrays
from experiments.m7_fast_flat import FastFlat
from experiments.m7_flat import FlatNSeq
from experiments.m7_grammar import Candidate, generate_candidates
from experiments.m7_numpy_flat import NumpyFlat
from experiments.m7_tissue import run_m7_tissue

OUT = RESULTS_ROOT / "step7"
SEEDS = tuple(range(30_000_000, 30_000_005))
SIZES = (4_000, 16_000, 64_000)
FLAT_PAR_WORKERS = 16
BOOTSTRAP_REPS = 5 ** 5
BOOTSTRAP_LOWER_RANK = math.ceil(0.025 * BOOTSTRAP_REPS) - 1
BOOTSTRAP_UPPER_RANK = math.ceil(0.975 * BOOTSTRAP_REPS) - 1
EVENT_INDEX = {event: index for index, event in enumerate(EVENT_IDS)}


def _snapshot():
    t = os.times()
    return time.process_time(), t.children_user + t.children_system


def _cpu_delta(start):
    end = _snapshot()
    proc = end[0] - start[0]
    child = max(0.0, end[1] - start[1])
    return proc, child, proc + child


def _write_gz(path: Path, rows: list[dict], fields: tuple[str, ...]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                           compresslevel=9, mtime=0) as gz:
            import io
            text = io.TextIOWrapper(gz, encoding="utf-8", newline="")
            writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
            text.flush()
            text.detach()


def _counts_first(blocks: tuple[EncodedBlock, ...]):
    return NumpyFlat.arrays_from_encoded(blocks)


def _accepted_flat(result):
    return {record.candidate.candidate_id for record in result.records
            if record.status == "ACCEPTED"}


def _accepted_tissue(result):
    return {cid for cid, status, _n, _v in result.records if status == "ACCEPTED"}


def _train_one(train, n: int, seed: int, candidates):
    source = sample_training_blocks(train, n, seed, "training_subsample_replicates")
    sample = encode_sample(source)
    counts, first = _counts_first(sample)
    run_rows = []
    candidate_rows = []
    models = {}

    t0 = time.perf_counter(); c0 = _snapshot()
    seq = FlatNSeq(candidates).mine(sample)
    wall = time.perf_counter() - t0
    proc, child, cpu = _cpu_delta(c0)
    accepted = _accepted_flat(seq)
    seq_map = {r.candidate.candidate_id: (r.status, r.n_L, r.v_L) for r in seq.records}
    run_rows.append({"system":"Flat-N-seq","n":n,"seed":seed,"status":"OK",
        "accepted_count":len(accepted),"operations":seq.logical_operations,
        "ticks":0,"packets":0,"wall_seconds":wall,"process_cpu_seconds":proc,
        "child_cpu_seconds":child,"total_cpu_seconds":cpu,"workers":1})
    models["Flat-N-seq"] = {"accepted":accepted}

    t0 = time.perf_counter(); c0 = _snapshot()
    par = flat_n_par(sample, workers=FLAT_PAR_WORKERS)
    wall = time.perf_counter() - t0
    proc, child, cpu = _cpu_delta(c0)
    par_map = {r.candidate_id: (r.status, r.n_L, r.v_L) for r in par.rows}
    par_accepted = {cid for cid, (state, _n, _v) in par_map.items() if state == "ACCEPTED"}
    par_matches = sum(seq_map[cid] == par_map[cid] for cid in seq_map)
    run_rows.append({"system":"Flat-N-par","n":n,"seed":seed,"status":"OK",
        "accepted_count":len(par_accepted),"operations":par.operations,
        "ticks":0,"packets":0,"wall_seconds":wall,"process_cpu_seconds":proc,
        "child_cpu_seconds":child,"total_cpu_seconds":cpu,"workers":FLAT_PAR_WORKERS})
    models["Flat-N-par"] = {"accepted":par_accepted,"identity_matches":par_matches}

    t0 = time.perf_counter(); c0 = _snapshot()
    tissue = run_m7_tissue(sample)
    wall = time.perf_counter() - t0
    proc, child, cpu = _cpu_delta(c0)
    tissue_map = {cid:(state,nl,vl) for cid,state,nl,vl in tissue.records}
    tissue_accepted = {cid for cid,(state,_nl,_vl) in tissue_map.items() if state=="ACCEPTED"}
    tissue_matches = sum(seq_map[cid] == tissue_map.get(cid) for cid in seq_map)
    run_rows.append({"system":"EGCRN","n":n,"seed":seed,"status":tissue.status,
        "accepted_count":len(tissue_accepted),"operations":tissue.operations,
        "ticks":tissue.ticks,"packets":tissue.packets,"wall_seconds":wall,
        "process_cpu_seconds":proc,"child_cpu_seconds":child,"total_cpu_seconds":cpu,
        "workers":1,"dropped_packets":tissue.dropped_packets})
    models["EGCRN"] = {"accepted":tissue_accepted,"identity_matches":tissue_matches}

    if par_matches != CANDIDATE_COUNT or tissue_matches != CANDIDATE_COUNT:
        raise AssertionError(f"decision identity mismatch for n={n}, seed={seed}")
    if accepted != par_accepted or accepted != tissue_accepted:
        raise AssertionError(f"accepted set mismatch for n={n}, seed={seed}")

    for candidate in candidates:
        state,nl,vl=seq_map[candidate.candidate_id]
        candidate_rows.append({"n":n,"seed":seed,"candidate_id":candidate.candidate_id,
                               "status":state,"n_L":nl,"v_L":vl})

    t0 = time.perf_counter(); c0 = _snapshot()
    synth_vectors, synth_info = _z3_synth(sample, counts, candidates)
    wall = time.perf_counter() - t0
    proc, child, cpu = _cpu_delta(c0)
    run_rows.append({"system":"z3-synth","n":n,"seed":seed,"status":synth_info["state"],
        "accepted_count":len(synth_vectors),"operations":synth_info["operations"],
        "ticks":0,"packets":0,"wall_seconds":wall,"process_cpu_seconds":proc,
        "child_cpu_seconds":child,"total_cpu_seconds":cpu,"workers":1,
        "solutions":synth_info["solutions"],"solver_calls":synth_info["calls"]})
    models["z3-synth"] = {"vectors":synth_vectors}

    from experiments.vendor.loglizer.models.InvariantsMiner import InvariantsMiner
    t0 = time.perf_counter(); c0 = _snapshot()
    miner = InvariantsMiner()
    with contextlib.redirect_stdout(open(os.devnull, "w")):
        miner.fit(counts)
    wall = time.perf_counter() - t0
    proc, child, cpu = _cpu_delta(c0)
    model_dict = {tuple(k): tuple(int(v) for v in theta)
                  for k,theta in (miner.invariants_dict or {}).items()}
    run_rows.append({"system":"Invariant Miner","n":n,"seed":seed,"status":"OK",
        "accepted_count":len(model_dict),"operations":int(counts.size),"ticks":0,
        "packets":0,"wall_seconds":wall,"process_cpu_seconds":proc,
        "child_cpu_seconds":child,"total_cpu_seconds":cpu,"workers":1})
    models["Invariant Miner"] = {"model":miner,"invariants":model_dict}

    t0=time.perf_counter(); c0=_snapshot()
    seen_events = {e for b in sample for e in EVENT_IDS if b.count(e)}
    vectors = {tuple(b._counts) for b in sample}
    trivial_wall=time.perf_counter()-t0
    trivial_proc,trivial_child,trivial_cpu=_cpu_delta(c0)
    run_rows.extend([
        {"system":"Trivial unseen-event","n":n,"seed":seed,"status":"OK",
         "accepted_count":"","profile_size":len(seen_events),"operations":len(sample)*len(EVENT_IDS),
         "ticks":0,"packets":0,"wall_seconds":trivial_wall,"process_cpu_seconds":trivial_proc,
         "child_cpu_seconds":trivial_child,"total_cpu_seconds":trivial_cpu,"workers":1},
        {"system":"Trivial unseen-vector","n":n,"seed":seed,"status":"OK",
         "accepted_count":"","profile_size":len(vectors),"operations":len(sample)*len(EVENT_IDS),
         "ticks":0,"packets":0,"wall_seconds":trivial_wall,"process_cpu_seconds":trivial_proc,
         "child_cpu_seconds":trivial_child,"total_cpu_seconds":trivial_cpu,"workers":1},
    ])
    models["trivial"] = {"seen_events":seen_events,"vectors":vectors}
    return run_rows,candidate_rows,models


def _z3_synth(sample, counts, candidates):
    z3.set_param(memory_max_size=2048)
    coeff=[z3.Int(f"m7_step7_a_{i}") for i in range(len(EVENT_IDS))]
    solver=z3.Solver(); solver.set(timeout=60_000,random_seed=0)
    solver.add(*[z3.And(x>=-3,x<=3) for x in coeff])
    nonzero=[z3.If(x!=0,1,0) for x in coeff]
    solver.add(z3.Sum(nonzero)>=2,z3.Sum(nonzero)<=3)
    nonempty=np.any(counts,axis=1)
    for row in counts[nonempty]:
        solver.add(z3.Sum([coeff[j]*int(v) for j,v in enumerate(row) if v])==0)
    vectors=[]; found=calls=0; state="solution_cap"; start=time.perf_counter()
    from experiments.m7_acceptance import acceptance_test
    while found<500:
        check=solver.check(); calls+=1
        if check==z3.unsat:
            state="unsat"; break
        if check!=z3.sat:
            state="timeout_or_unknown"; break
        model=solver.model()
        vector=tuple(model.eval(x,model_completion=True).as_long() for x in coeff)
        ids=[i for i,x in enumerate(vector) if x]
        info=np.any(counts[:,ids]!=0,axis=1)
        values=counts[:,ids]@np.asarray([vector[i] for i in ids],dtype=np.int64)
        n=int(np.count_nonzero(info)); v=int(np.count_nonzero(info&(values!=0)))
        found+=1
        if acceptance_test(n,v).accepted:
            vectors.append(vector)
        solver.add(z3.Or(*[x!=y for x,y in zip(coeff,vector,strict=True)]))
    ops=int(counts.size*max(1,found))
    return tuple(vectors),{"state":state,"solutions":found,"calls":calls,
        "operations":ops,"elapsed_seconds":time.perf_counter()-start}


def _open_holdout_once(loader: DatasetLoader):
    if os.environ.get("M7_OPEN_HOLDOUT") is not None:
        raise RuntimeError("M7_OPEN_HOLDOUT must be unset before the single open")
    os.environ["M7_OPEN_HOLDOUT"]="1"
    manifest={}
    with gzip.open(loader.manifest_path,"rt",encoding="utf-8",newline="") as stream:
        for row in csv.DictReader(stream):
            manifest[row["block_id"]]=row["window"]
    labels={}
    with loader.labels_path.open("r",encoding="utf-8-sig",newline="") as stream:
        for row in csv.DictReader(stream):
            labels[row["BlockId"]]=row["Label"]
    holdout_ids={bid for bid,window in manifest.items() if window=="holdout"}
    all_anomaly_ids={bid for bid,label in labels.items() if label=="Anomaly"}
    wanted=holdout_ids|all_anomaly_ids
    selected={}
    with loader.traces_path.open("r",encoding="utf-8-sig",newline="") as stream:
        for row in csv.DictReader(stream):
            bid=row["BlockId"]
            if bid in wanted:
                events=tuple(part for part in row["Features"].strip("[]").split(",") if part)
                selected[bid]=SourceBlock(bid,events,manifest[bid])
    if set(selected)!=wanted:
        raise ValueError(f"holdout evaluation input mismatch: {len(wanted-set(selected))} blocks missing")
    holdout_all=sorted((selected[x] for x in holdout_ids),key=lambda b:b.block_id)
    holdout_normal=[b for b in holdout_all if labels[b.block_id]=="Normal"]
    holdout_anomaly=[b for b in holdout_all if labels[b.block_id]=="Anomaly"]
    all_anomalies=sorted((selected[x] for x in all_anomaly_ids),key=lambda b:b.block_id)
    widened=holdout_normal+all_anomalies
    return {
        "holdout_all":encode_sample(holdout_all),
        "holdout_normal":encode_sample(holdout_normal),
        "holdout_labels_all":tuple(1 if labels[b.block_id]=="Anomaly" else 0 for b in holdout_all),
        "widened":encode_sample(widened),
        "widened_labels":tuple([0]*len(holdout_normal)+[1]*len(all_anomalies)),
        "holdout_normal_count":len(holdout_normal),
        "holdout_anomaly_count":len(holdout_anomaly),
        "all_anomaly_count":len(all_anomalies),
        "manifest_holdout_count":len(holdout_ids),
    }


def _candidate_stats(candidate: Candidate, counts, first):
    info,bad=FastFlat._masks(candidate,counts,first)
    n=int(np.count_nonzero(info)); v=int(np.count_nonzero(info&bad))
    lo,hi=_cp_interval(v,n)
    return n,v,lo,hi


def _cp_interval(successes: int, trials: int, alpha: float=0.05):
    if trials==0: return None,None
    from scipy.stats import beta
    lower=0.0 if successes==0 else float(beta.ppf(alpha/2,successes,trials-successes+1))
    upper=1.0 if successes==trials else float(beta.ppf(1-alpha/2,successes+1,trials-successes))
    return lower,upper


def _cluster_bootstrap(values_by_seed: list[float | None]):
    values=[float(v) for v in values_by_seed if v is not None]
    if len(values)!=5: return None,None
    estimates=[]
    for idxs in itertools.product(range(5),repeat=5):
        estimates.append(sum(values[i] for i in idxs)/5)
    estimates.sort()
    return estimates[BOOTSTRAP_LOWER_RANK],estimates[BOOTSTRAP_UPPER_RANK]


def _cluster_bootstrap_pooled(counts_by_seed: list[tuple[int,int]]):
    if len(counts_by_seed)!=5: return None,None,0
    estimates=[]
    for idxs in itertools.product(range(5),repeat=5):
        success=sum(counts_by_seed[i][0] for i in idxs)
        total=sum(counts_by_seed[i][1] for i in idxs)
        estimates.append(success/total if total else float("nan"))
    estimates=[x for x in estimates if math.isfinite(x)]
    valid=len(estimates)
    if valid < 2969: return None,None,valid
    estimates.sort()
    low_rank=math.ceil(0.025*valid)-1
    high_rank=math.ceil(0.975*valid)-1
    return estimates[low_rank],estimates[high_rank],valid


def _metrics(y_true, y_pred):
    tp=sum(bool(a) and bool(b) for a,b in zip(y_true,y_pred,strict=True))
    fp=sum(not bool(a) and bool(b) for a,b in zip(y_true,y_pred,strict=True))
    fn=sum(bool(a) and not bool(b) for a,b in zip(y_true,y_pred,strict=True))
    tn=len(y_true)-tp-fp-fn
    precision=tp/(tp+fp) if tp+fp else None
    recall=tp/(tp+fn) if tp+fn else None
    f1=(2*precision*recall/(precision+recall) if precision is not None and recall is not None and precision+recall else (0.0 if precision is not None and recall is not None else None))
    fpr=fp/(fp+tn) if fp+tn else None
    return {"tp":tp,"fp":fp,"fn":fn,"tn":tn,"precision":precision,
            "recall":recall,"f1":f1,"false_positive_rate":fpr}


def _metrics_from_counts(counts):
    tp,fp,fn,tn=(counts[k] for k in ("tp","fp","fn","tn"))
    precision=tp/(tp+fp) if tp+fp else None
    recall=tp/(tp+fn) if tp+fn else None
    f1=(2*precision*recall/(precision+recall) if precision is not None and recall is not None and precision+recall else (0.0 if precision is not None and recall is not None else None))
    fpr=fp/(fp+tn) if fp+tn else None
    return {"precision":precision,"recall":recall,"f1":f1,"false_positive_rate":fpr}


def _predict_invariant_set(accepted: set[str], candidates, blocks):
    selected=[c for c in candidates if c.candidate_id in accepted]
    counts,first=_counts_first(blocks)
    prediction=np.zeros(len(blocks),dtype=bool)
    for candidate in selected:
        info,bad=FastFlat._masks(candidate,counts,first)
        prediction |= info&bad
    return prediction


def _predict_synth(vectors, blocks):
    counts,_=_counts_first(blocks)
    prediction=np.zeros(len(blocks),dtype=bool)
    for vector in vectors:
        ids=[i for i,x in enumerate(vector) if x]
        prediction |= (counts[:,ids]@np.asarray([vector[i] for i in ids],dtype=np.int64))!=0
    return prediction


def _predict_miner(invariants, counts):
    score=np.zeros(counts.shape[0],dtype=float)
    for invariant in invariants:
        cols=np.asarray(invariant["cols"],dtype=np.intp)
        theta=np.asarray(invariant["theta"],dtype=np.int64)
        score+=np.abs(counts[:,cols]@theta)
    return score>1e-6


def _holdout_analysis(models_by_case, candidates, holdout, training_rows, candidate_rows):
    hrows=[]; cand_rows=[]; pred_rows=[]
    per_seed_c1={}
    for (n,seed),models in models_by_case.items():
        accepted=models["EGCRN"]["accepted"]
        defined=correct=undefined=0
        normal_counts,normal_first=_counts_first(holdout["holdout_normal"])
        for c in candidates:
            if c.candidate_id not in accepted: continue
            hn,hv,lo,hi=_candidate_stats(c,normal_counts,normal_first)
            state="UNDEFINED" if hn==0 else "TRUE" if hv/hn<=0.001 else "FALSE"
            if state=="UNDEFINED": undefined+=1
            else:
                defined+=1; correct+=int(state=="TRUE")
            cand_rows.append({"n":n,"seed":seed,"candidate_id":c.candidate_id,
                "holdout_n":hn,"holdout_v":hv,"violation_rate":"" if hn==0 else hv/hn,
                "cp95_lower":"" if lo is None else lo,"cp95_upper":"" if hi is None else hi,
                "truth_state":state})
        p=correct/defined if defined else None
        normal_pred=_predict_invariant_set(accepted,candidates,holdout["holdout_normal"])
        false_rejection=float(np.count_nonzero(normal_pred)/len(normal_pred)) if len(normal_pred) else None
        per_seed_c1[n,seed]={"defined":defined,"correct":correct,"undefined":undefined,"precision":p}
        hrows.append({"n":n,"seed":seed,"accepted_pairs":len(accepted),
            "defined_pairs":defined,"true_pairs":correct,"undefined_pairs":undefined,
            "holdout_precision":p,"holdout_normal_false_rejection":false_rejection})

        for view,blocks,y_true in (
            ("holdout_window",holdout["holdout_all"],holdout["holdout_labels_all"]),
            ("holdout_normal_plus_all_anomalies",holdout["widened"],holdout["widened_labels"]),
        ):
            counts,first=_counts_first(blocks)
            y_pred={}
            y_pred["EGCRN"]=_predict_invariant_set(accepted,candidates,blocks)
            y_pred["Flat-N-seq"]=y_pred["EGCRN"].copy()
            y_pred["Flat-N-par"]=y_pred["EGCRN"].copy()
            models_here=models
            y_pred["Invariant Miner"]=_predict_miner(models_here["Invariant Miner"]["invariants"],counts)
            y_pred["z3-synth"]=_predict_synth(models_here["z3-synth"]["vectors"],blocks)
            seen=models_here["trivial"]["seen_events"]
            unseen_cols=[i for i,event in enumerate(EVENT_IDS) if event not in seen]
            y_pred["Trivial unseen-event"]=(np.any(counts[:,unseen_cols]>0,axis=1) if unseen_cols else np.zeros(len(blocks),dtype=bool))
            seen_vectors=models_here["trivial"]["vectors"]
            y_pred["Trivial unseen-vector"]=np.asarray([tuple(row) not in seen_vectors for row in counts],dtype=bool)
            for system,pred in y_pred.items():
                metrics=_metrics(y_true,pred)
                pred_rows.append({"n":n,"seed":seed,"view":view,"system":system,**metrics})

    summary=[]
    for n in SIZES:
        cells=[per_seed_c1[n,s] for s in SEEDS]
        total_defined=sum(x["defined"] for x in cells); total_correct=sum(x["correct"] for x in cells)
        cluster_precision=[x["precision"] for x in cells]
        pooled=total_correct/total_defined if total_defined else None
        pooled_ci=_cluster_bootstrap_pooled([(x["correct"],x["defined"]) for x in cells])
        lower_ci=_cluster_bootstrap(cluster_precision)
        summary.append({"metric":"C1_holdout_precision","n":n,"accepted_pairs":sum(x["defined"]+x["undefined"] for x in cells),
            "defined_pairs":total_defined,"true_pairs":total_correct,"undefined_pairs":sum(x["undefined"] for x in cells),
            "pooled_precision":pooled,"cluster_bootstrap95_pooled_lower":pooled_ci[0],
            "cluster_bootstrap95_pooled_upper":pooled_ci[1],
            "cluster_bootstrap_valid_resamples":pooled_ci[2],
            "replicate_mean_precision":float(np.mean(cluster_precision)) if all(x is not None for x in cluster_precision) else None,
            "cluster_bootstrap95_replicate_mean_lower":lower_ci[0],
            "cluster_bootstrap95_replicate_mean_upper":lower_ci[1],
            "mean_holdout_normal_false_rejection":float(np.mean([h["holdout_normal_false_rejection"] for h in hrows if h["n"]==n])),
            "cluster_bootstrap95_false_rejection":_cluster_bootstrap([h["holdout_normal_false_rejection"] for h in hrows if h["n"]==n])})
    for n in SIZES:
        for view in ("holdout_window","holdout_normal_plus_all_anomalies"):
            for system in ("EGCRN","Flat-N-seq","Flat-N-par","Invariant Miner","z3-synth",
                           "Trivial unseen-event","Trivial unseen-vector"):
                reps=[r for r in pred_rows if r["n"]==n and r["view"]==view and r["system"]==system]
                if len(reps)!=5: continue
                pooled_counts={key:sum(r[key] for r in reps) for key in ("tp","fp","fn","tn")}
                pooled_metrics=_metrics_from_counts(pooled_counts)
                row={"metric":"anomaly","n":n,"view":view,"system":system,**pooled_counts}
                for metric in ("precision","recall","f1","false_positive_rate"):
                    values=[r[metric] for r in reps]
                    low,high=_cluster_bootstrap(values)
                    row[f"replicate_mean_{metric}"]=float(np.mean(values)) if all(x is not None for x in values) else None
                    row[f"cluster_bootstrap95_{metric}_lower"]=low
                    row[f"cluster_bootstrap95_{metric}_upper"]=high
                    row[f"pooled_{metric}"]=pooled_metrics[metric]
                summary.append(row)
    return hrows,cand_rows,pred_rows,summary


def _full_train_reference(train,candidates):
    counts=np.zeros((len(train),len(EVENT_IDS)),dtype=np.int64)
    first=np.full((len(train),len(EVENT_IDS)),-1,dtype=np.int64)
    for row,block in enumerate(train):
        for pos,event in enumerate(block.events):
            col=EVENT_INDEX[event]
            counts[row,col]+=1
            if first[row,col]<0: first[row,col]=pos
    fast=FastFlat(candidates).mine(counts,first)
    return {r.candidate.candidate_id for r in fast.records if r.status=="ACCEPTED"},fast


def prepare_training() -> int:
    if os.environ.get("M7_OPEN_HOLDOUT") is not None:
        raise RuntimeError("M7_OPEN_HOLDOUT must remain unset during train-only preparation")
    OUT.mkdir(parents=True,exist_ok=True)
    if (OUT/"holdout_open_attempt.json").exists():
        raise RuntimeError("holdout opening was already attempted; refusing another run")
    loader=DatasetLoader(); candidates=generate_candidates(); train=loader.load_normal_blocks("train")
    all_run_rows=[]; all_candidate_rows=[]; models_by_case={}
    t_start=time.perf_counter(); cpu_start=_snapshot()
    for n in SIZES:
        for seed in SEEDS:
            run_rows,candidate_rows,models=_train_one(train,n,seed,candidates)
            all_run_rows.extend(run_rows); all_candidate_rows.extend(candidate_rows)
            models_by_case[n,seed]=models
            print(f"train n={n} seed={seed}: accepted={len(models['EGCRN']['accepted'])} identity=PASS",flush=True)
    ref_ids,ref_cost=_full_train_reference(train,candidates)
    reference_rows=[{"candidate_id":c.candidate_id,
                     "accepted_full_train":int(c.candidate_id in ref_ids)} for c in candidates]
    _write_gz(OUT/"training_runs.csv.gz",all_run_rows,tuple(sorted({k for row in all_run_rows for k in row})))
    _write_gz(OUT/"training_candidates.csv.gz",all_candidate_rows,tuple(all_candidate_rows[0]))
    _write_gz(OUT/"full_train_reference.csv.gz",reference_rows,tuple(reference_rows[0]))
    serializable={}
    for (n,seed),models in models_by_case.items():
        serializable[f"{n}:{seed}"]={
            "EGCRN":{"accepted":sorted(models["EGCRN"]["accepted"])},
            "Flat-N-seq":{"accepted":sorted(models["Flat-N-seq"]["accepted"])},
            "Flat-N-par":{"accepted":sorted(models["Flat-N-par"]["accepted"])},
            "z3-synth":{"vectors":[list(v) for v in models["z3-synth"]["vectors"]]},
            "Invariant Miner":{"invariants":[{"cols":list(cols),"theta":list(theta)}
                for cols,theta in sorted(models["Invariant Miner"]["invariants"].items())]},
            "trivial":{"seen_events":sorted(models["trivial"]["seen_events"]),
                "vectors":[list(v) for v in sorted(models["trivial"]["vectors"])]}}
    with (OUT/"training_models.json.gz").open("wb") as raw:
        with gzip.GzipFile(filename="",mode="wb",fileobj=raw,compresslevel=9,mtime=0) as gz:
            gz.write((json.dumps(serializable,sort_keys=True,separators=(",",":"))+"\n").encode("utf-8"))
    training_summary=[]
    for system in sorted({r["system"] for r in all_run_rows}):
        for n in SIZES:
            group=[r for r in all_run_rows if r["system"]==system and r["n"]==n]
            if len(group)!=5: continue
            row={"system":system,"n":n,"runs":len(group)}
            for metric in ("accepted_count","operations","ticks","packets","wall_seconds","total_cpu_seconds"):
                vals=[float(r[metric]) for r in group if r.get(metric) not in (None,"")]
                if len(vals)==5:
                    low,high=_cluster_bootstrap(vals)
                    row[f"mean_{metric}"]=float(np.mean(vals))
                    row[f"bootstrap95_{metric}_lower"]=low
                    row[f"bootstrap95_{metric}_upper"]=high
            training_summary.append(row)
    _write_gz(OUT/"training_summary.csv.gz",training_summary,tuple(sorted({k for r in training_summary for k in r})))
    proc,child,cpu=_cpu_delta(cpu_start)
    meta={"status":"TRAINING_READY","holdout_open":False,"holdout_environment_variable_set":False,
        "source_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        "preregistration_commit":"0667beb1a3590b686735cb6754fddcb17753cbb2",
        "plan_source_commit":"f238af2846372df7f067e97d9de1b81ec2cd7760",
        "training_seeds":SEEDS,"training_sizes":SIZES,"flat_par_workers":FLAT_PAR_WORKERS,
        "candidate_count":CANDIDATE_COUNT,"full_train_reference_count":len(ref_ids),
        "full_train_reference_operations":ref_cost.logical_operations,
        "wall_seconds":time.perf_counter()-t_start,"process_cpu_seconds":proc,
        "child_cpu_seconds":child,"total_cpu_seconds":cpu}
    (OUT/"training_ready_meta.json").write_text(json.dumps(meta,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(meta,indent=2),flush=True)
    return 0


def open_holdout_evaluation() -> int:
    if os.environ.get("M7_OPEN_HOLDOUT") is not None:
        raise RuntimeError("M7_OPEN_HOLDOUT must be unset before the single open")
    OUT.mkdir(parents=True,exist_ok=True)
    attempt_path=OUT/"holdout_open_attempt.json"
    if attempt_path.exists():
        raise RuntimeError("holdout opening was already attempted; refusing another read")
    model_path=OUT/"training_models.json.gz"
    if not model_path.exists(): raise FileNotFoundError("train-only models missing; holdout stays sealed")
    loader=DatasetLoader()
    with gzip.open(model_path,"rt",encoding="utf-8") as stream: raw_models=json.load(stream)
    models_by_case={}
    for key,models in raw_models.items():
        n_s,seed_s=key.split(":")
        models_by_case[int(n_s),int(seed_s)]={
            "EGCRN":{"accepted":set(models["EGCRN"]["accepted"])},
            "Flat-N-seq":{"accepted":set(models["Flat-N-seq"]["accepted"])},
            "Flat-N-par":{"accepted":set(models["Flat-N-par"]["accepted"])},
            "z3-synth":{"vectors":tuple(tuple(v) for v in models["z3-synth"]["vectors"])},
            "Invariant Miner":{"invariants":models["Invariant Miner"]["invariants"]},
            "trivial":{"seen_events":set(models["trivial"]["seen_events"]),
                "vectors":set(tuple(v) for v in models["trivial"]["vectors"])}}
    if set(models_by_case)!={(n,s) for n in SIZES for s in SEEDS}:
        raise ValueError("train-only models do not match the registered 15 runs")
    candidates=generate_candidates(); start=time.perf_counter(); cpu_start=_snapshot()
    attempt={"state":"OPENING","timestamp_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()),
        "source_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        "preregistration_commit":"0667beb1a3590b686735cb6754fddcb17753cbb2"}
    with attempt_path.open("x",encoding="utf-8",newline="\n") as stream:
        stream.write(json.dumps(attempt,sort_keys=True)+"\n"); stream.flush(); os.fsync(stream.fileno())
    # The sole authorized holdout read happens in this call.
    holdout=_open_holdout_once(loader)
    hrows,cand_rows,pred_rows,summary=_holdout_analysis(models_by_case,candidates,holdout,[],[])
    _write_gz(OUT/"holdout_candidate_soundness.csv.gz",cand_rows,tuple(cand_rows[0]) if cand_rows else ())
    _write_gz(OUT/"holdout_replicate_soundness.csv.gz",hrows,tuple(hrows[0]) if hrows else ())
    _write_gz(OUT/"holdout_anomaly_metrics.csv.gz",pred_rows,tuple(pred_rows[0]) if pred_rows else ())
    _write_gz(OUT/"holdout_summary.csv.gz",summary,tuple(sorted({k for row in summary for k in row})) if summary else ())
    with gzip.open(OUT/"full_train_reference.csv.gz","rt",encoding="utf-8",newline="") as stream:
        ref_ids={row["candidate_id"] for row in csv.DictReader(stream) if row["accepted_full_train"]=="1"}
    recall_rows=[]
    for n in SIZES:
        for seed in SEEDS:
            accepted=models_by_case[n,seed]["EGCRN"]["accepted"]
            recall_rows.append({"n":n,"seed":seed,"accepted":len(accepted),
                "reference_count":len(ref_ids),"intersection":len(accepted&ref_ids),
                "reference_recall":len(accepted&ref_ids)/len(ref_ids) if ref_ids else None})
    _write_gz(OUT/"reference_recall.csv.gz",recall_rows,tuple(recall_rows[0]))
    recall_summary=[]
    for n in SIZES:
        vals=[r["reference_recall"] for r in recall_rows if r["n"]==n]
        low,high=_cluster_bootstrap(vals)
        recall_summary.append({"n":n,"replicates":len(vals),"mean_reference_recall":float(np.mean(vals)),
            "cluster_bootstrap95_lower":low,"cluster_bootstrap95_upper":high})
    _write_gz(OUT/"reference_recall_summary.csv.gz",recall_summary,tuple(recall_summary[0]))
    proc,child,cpu=_cpu_delta(cpu_start)
    meta={"status":"COMPLETE","source_commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
        "preregistration_commit":"0667beb1a3590b686735cb6754fddcb17753cbb2",
        "plan_source_commit":"f238af2846372df7f067e97d9de1b81ec2cd7760",
        "command":"python -m experiments.experiment_011_m7_step7 --open-holdout",
        "holdout_open":True,"holdout_opened_once":True,"holdout_environment_variable_set":True,
        "holdout_normal_blocks":holdout["holdout_normal_count"],"holdout_anomaly_blocks":holdout["holdout_anomaly_count"],
        "all_anomaly_blocks":holdout["all_anomaly_count"],"holdout_manifest_blocks":holdout["manifest_holdout_count"],
        "training_seeds":SEEDS,"training_sizes":SIZES,"flat_par_workers":FLAT_PAR_WORKERS,
        "cluster_bootstrap_resamples":BOOTSTRAP_REPS,"wall_seconds":time.perf_counter()-start,
        "process_cpu_seconds":proc,"child_cpu_seconds":child,"total_cpu_seconds":cpu,
        "metrics_not_measured":["M-R retraction","matched-flat M-F dropout","matched-flat M-D depth","r=2 replication"]}
    (OUT/"run_meta.json").write_text(json.dumps(meta,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    attempt.update({"state":"COMPLETE","holdout_opened_once":True,
        "completed_at_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())})
    attempt_path.write_text(json.dumps(attempt,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(meta,indent=2),flush=True)
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--prepare-training",action="store_true")
    group.add_argument("--open-holdout",action="store_true")
    args=parser.parse_args()
    return prepare_training() if args.prepare_training else open_holdout_evaluation()


if __name__=="__main__":
    raise SystemExit(main())
