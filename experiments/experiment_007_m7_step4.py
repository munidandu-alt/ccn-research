"""M7 Step 4 engine decision-identity harness; holdout stays sealed."""
from __future__ import annotations
import argparse, csv, gzip, json, os, random, subprocess, time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any
os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
import numpy as np
from experiments.m7_calibration import _eligibility_by_family, _population_for_run, load_committed_condition_table
from experiments.m7_constants import EVENT_IDS, RESULTS_ROOT, SMOKE_PURPOSE, derive_seed
from experiments.m7_data import DatasetLoader
from experiments.m7_encoder import BlockObs, EncodedBlock, encode_sample
from experiments.m7_fast_flat import FastFlat
from experiments.m7_flat import FlatNSeq
from experiments.m7_grammar import generate_candidates
from experiments.m7_numpy_flat import NumpyFlat
from experiments.m7_tissue import TissueRun, build_m7_tissue, run_m7_tissue

OUT=RESULTS_ROOT/"step4"
STEP3B=RESULTS_ROOT/"step3b"/"per_run.csv.gz"
FIELDS=("suite","condition_id","seed","sample_size","run_status","identity_equal","mismatch_count","accepted_ids_equal_step3b","flat_accepted_count","tissue_accepted_count","flat_operations","tissue_operations","ticks","packets","dropped_packets","flat_wall_seconds","tissue_wall_seconds","network_spec_digest")


def _encode_arrays(counts, first):
    result=[]
    for ref in range(counts.shape[0]):
        row=tuple(int(v) for v in counts[ref]); present=[i for i,v in enumerate(row) if v>0]
        ordered=sorted(present,key=lambda i:(float(first[ref,i]),i)); rank={i:r for r,i in enumerate(ordered)}
        obs=tuple(BlockObs(ref,EVENT_IDS[i],row[i],rank[i]) for i in present)
        result.append(EncodedBlock(ref,obs,row,tuple(rank.get(i) for i in range(len(EVENT_IDS)))))
    return tuple(result)


def _measure(encoded, suite, condition_id, seed, expected=None):
    start=time.perf_counter(); flat=FlatNSeq().mine(encoded); flat_s=time.perf_counter()-start
    tissue=run_m7_tissue(encoded)
    a={r.candidate.candidate_id:(r.status,r.n_L,r.v_L) for r in flat.records}
    b={cid:(status,n,v) for cid,status,n,v in tissue.records}
    mismatches=[cid for cid in a if a[cid]!=b.get(cid)]
    flat_acc={cid for cid,(s,_,_) in a.items() if s=="ACCEPTED"}
    tissue_acc={cid for cid,(s,_,_) in b.items() if s=="ACCEPTED"}
    return {"suite":suite,"condition_id":condition_id,"seed":seed,"sample_size":len(encoded),
        "run_status":tissue.status,"identity_equal":not mismatches,"mismatch_count":len(mismatches),
        "accepted_ids_equal_step3b":"" if expected is None else tissue_acc==expected,
        "flat_accepted_count":len(flat_acc),"tissue_accepted_count":len(tissue_acc),
        "flat_operations":flat.logical_operations,"tissue_operations":tissue.operations,
        "ticks":tissue.ticks,"packets":tissue.packets,"dropped_packets":tissue.dropped_packets,
        "flat_wall_seconds":f"{flat_s:.6f}","tissue_wall_seconds":f"{tissue.wall_seconds:.6f}",
        "network_spec_digest":tissue.network_spec_digest,"_mismatches":mismatches}


def _smokes():
    if os.environ.get("M7_OPEN_HOLDOUT") is not None: raise RuntimeError("M7_OPEN_HOLDOUT must be unset")
    train=DatasetLoader().load_normal_blocks("train"); rows=[]
    for k,n in enumerate((4000,16000,64000)):
        seed=30900000+k; rng=random.Random(derive_seed(SMOKE_PURPOSE,seed)); enc=encode_sample(rng.sample(train,n))
        row=_measure(enc,"train_smoke",f"train_n{n}",seed)
        if n==4000 and row["tissue_accepted_count"]!=0: row["_mismatches"].append("S0 failure")
        rows.append(row); print(f"train smoke n={n}: status={row['run_status']} identity={row['identity_equal']} ticks={row['ticks']} ops={row['tissue_operations']}",flush=True)
    return rows


def _read_refs():
    conditions=load_committed_condition_table(); starts={c.condition_id:c.registered_seed_start for c in conditions}; refs={}
    with gzip.open(STEP3B,"rt",encoding="utf-8",newline="") as f:
        for row in csv.DictReader(f):
            seed=int(row["seed"]); cid=row["condition_id"]
            if cid in starts and 0<=seed-starts[cid]<50: refs[cid,seed]=set(json.loads(row["accepted_ids"]))
    if len(refs)!=len(conditions)*50: raise ValueError(f"Expected {len(conditions)*50} reference rows, got {len(refs)}")
    return refs


_CTX={}
def _init_worker():
    if os.environ.get("M7_OPEN_HOLDOUT") is not None: raise RuntimeError("M7_OPEN_HOLDOUT must be unset")
    cal=DatasetLoader().load_normal_blocks("calibration"); candidates=generate_candidates(); fast=FastFlat(candidates)
    enc=encode_sample(cal); counts,first=NumpyFlat.arrays_from_encoded(enc); labels=fast.label_population(counts,first)
    _CTX.clear(); _CTX.update(cal=cal,candidates=candidates,fast=fast,counts=counts,first=first,
        labels=labels,eligible=_eligibility_by_family(labels,candidates),refs=_read_refs())


def _case(task):
    condition,seed=task; c=_CTX; rng=np.random.default_rng(derive_seed("null_and_decoy_runs",seed))
    counts,first,_,status,_=_population_for_run(condition,rng,c["cal"],c["counts"],c["first"],c["labels"],c["candidates"],c["eligible"],c["fast"])
    if status!="OK": raise RuntimeError(f"Population status {status}: {condition.condition_id}/{seed}")
    indices=rng.choice(len(c["cal"]),size=condition.sample_size,replace=False)
    return _measure(_encode_arrays(counts[indices],first[indices]),"registered_50",condition.condition_id,seed,c["refs"][condition.condition_id,seed])


def _subset(workers):
    conditions=load_committed_condition_table(); jobs=[(c,s) for c in conditions for s in range(c.registered_seed_start,c.registered_seed_start+50)]
    rows=[]; done={}
    with ProcessPoolExecutor(max_workers=workers,initializer=_init_worker) as pool:
        futures={pool.submit(_case,j):j for j in jobs}
        for f in as_completed(futures):
            c,seed=futures[f]; row=f.result(); rows.append(row); done[c.condition_id]=done.get(c.condition_id,0)+1
            if done[c.condition_id]==50: print(f"subset completed {c.condition_id}",flush=True)
            if row["mismatch_count"] or row["accepted_ids_equal_step3b"] is False or row["run_status"]!="OK": print(f"MISMATCH {c.condition_id}/{seed}: {row['_mismatches'][:5]}",flush=True)
    ordinal={c.condition_id:c.ordinal for c in conditions}; rows.sort(key=lambda r:(ordinal[r["condition_id"]],r["seed"]))
    return rows


def _write_gz(path,rows,fields):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open("wb") as raw, gzip.GzipFile(filename="",mode="wb",fileobj=raw,compresslevel=9,mtime=0) as gz:
        import io
        text=io.TextIOWrapper(gz,encoding="utf-8",newline="")
        w=csv.DictWriter(text,fieldnames=fields,lineterminator="\n"); w.writeheader()
        for r in rows: w.writerow({k:r[k] for k in fields})
        text.flush(); text.detach()


def _summary(rows):
    groups={}
    for r in rows: groups.setdefault((r["suite"],r["sample_size"]),[]).append(r)
    out=[]
    for (suite,n),g in sorted(groups.items()):
        out.append({"suite":suite,"sample_size":n,"runs":len(g),"identity_passes":sum(bool(r["identity_equal"]) for r in g),
          "accepted_id_match_passes":sum(r["accepted_ids_equal_step3b"] is True for r in g),
          "mean_ticks":f"{sum(r['ticks'] for r in g)/len(g):.6f}","mean_operations":f"{sum(r['tissue_operations'] for r in g)/len(g):.6f}",
          "mean_packets":f"{sum(r['packets'] for r in g)/len(g):.6f}","mean_wall_seconds":f"{sum(float(r['tissue_wall_seconds']) for r in g)/len(g):.6f}"})
    return out


def run(mode,workers):
    if os.environ.get("M7_OPEN_HOLDOUT") is not None: raise RuntimeError("M7_OPEN_HOLDOUT must remain unset")
    t0=time.time(); cpu0=time.process_time(); start=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime(t0)); commit=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    rows=[]
    if mode in ("all","smokes"): rows.extend(_smokes())
    if mode in ("all","subset"): rows.extend(_subset(workers))
    label="all" if mode=="all" else mode; OUT.mkdir(parents=True,exist_ok=True)
    _write_gz(OUT/f"{label}_per_run.csv.gz",rows,FIELDS)
    summ=_summary(rows); _write_gz(OUT/f"{label}_summary.csv.gz",summ,tuple(summ[0]) if summ else ())
    mismatch=sum(int(r["mismatch_count"]) for r in rows); acc_fail=sum(r["accepted_ids_equal_step3b"] is False for r in rows); end=time.time()
    meta={"status":"PASS" if not mismatch and not acc_fail and all(r["run_status"]=="OK" for r in rows) else "FAIL","source_commit":commit,"mode":mode,
      "command":f"python -m experiments.experiment_007_m7_step4 --{mode} --workers {workers}","holdout_open":False,"holdout_environment_variable_set":False,
      "workers":1 if mode=="smokes" else workers,"network_spec_digest":rows[0]["network_spec_digest"] if rows else build_m7_tissue().network_spec_digest,
      "runs":len(rows),"mismatch_count":mismatch,"accepted_ids_match_failures":acc_fail,"start_time_utc":start,
      "end_time_utc":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime(end)),"wall_seconds":end-t0,"process_cpu_seconds":time.process_time()-cpu0}
    (OUT/f"{label}_run_meta.json").write_text(json.dumps(meta,indent=2,sort_keys=True)+"\n",encoding="utf-8",newline="")
    print(json.dumps(meta,indent=2),flush=True); return 0 if meta["status"]=="PASS" else 2


def main():
    p=argparse.ArgumentParser(); g=p.add_mutually_exclusive_group(); g.add_argument("--smokes",action="store_true"); g.add_argument("--subset",action="store_true"); p.add_argument("--workers",type=int,default=8); a=p.parse_args()
    return run("smokes" if a.smokes else "subset" if a.subset else "all",a.workers)

if __name__=="__main__": raise SystemExit(main())
