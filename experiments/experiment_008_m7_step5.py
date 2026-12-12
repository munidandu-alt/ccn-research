from __future__ import annotations
import argparse,csv,json,os,platform,subprocess,time
from pathlib import Path
import numpy as np,z3
from experiments.m7_comparators import flat_n_par,invariant_miner,trivial_profiles,z3_check,z3_synth
from experiments.m7_constants import RESULTS_ROOT,SMOKE_PURPOSE
from experiments.m7_data import DatasetLoader,sample_training_blocks
from experiments.m7_encoder import encode_sample
from experiments.m7_flat import FlatNSeq

SIZES=(4000,16000,64000); SEEDS=(30900000,30900001,30900002); FLAT_PAR_WORKERS=16

def _cpu_snapshot():
    times=os.times()
    return {"process":time.process_time(),"children":times.children_user+times.children_system}

def _measure(fn,*args,python_workers=1,**kwargs):
    wall0=time.perf_counter(); cpu0=_cpu_snapshot()
    value=fn(*args,**kwargs)
    cpu1=_cpu_snapshot()
    process_cpu=cpu1["process"]-cpu0["process"]
    child_cpu=max(0.0,cpu1["children"]-cpu0["children"])
    return value,{"wall_seconds":time.perf_counter()-wall0,
        "process_cpu_seconds":process_cpu,"child_cpu_seconds":child_cpu,
        "total_cpu_seconds":process_cpu+child_cpu,"python_workers":python_workers}

def _native_threadpools():
    try:
        from threadpoolctl import threadpool_info
        return [{"user_api":x.get("user_api"),"internal_api":x.get("internal_api"),
                 "num_threads":x.get("num_threads")} for x in threadpool_info()]
    except ImportError:
        return []
def run(output_dir=None):
    out=Path(output_dir or RESULTS_ROOT/"step5"); out.mkdir(parents=True,exist_ok=True)
    train=DatasetLoader().load_normal_blocks("train"); rows=[]; all_start=time.perf_counter()
    all_cpu_start=_cpu_snapshot(); native_threads=_native_threadpools()
    for n,seed in zip(SIZES,SEEDS,strict=True):
        sample=encode_sample(sample_training_blocks(train,n,seed,SMOKE_PURPOSE))
        seq,t=_measure(lambda:FlatNSeq().mine(sample))
        rows.append({"system":"Flat-N-seq","n":n,"seed":seed,"accepted":sum(r.status=="ACCEPTED" for r in seq.records),"operations":seq.logical_operations,"timeouts":0,**t})
        par,t=_measure(lambda:flat_n_par(sample,workers=FLAT_PAR_WORKERS),python_workers=FLAT_PAR_WORKERS)
        a=[(r.candidate.candidate_id,r.status,r.n_L,r.v_L) for r in seq.records]
        b=[(r.candidate_id,r.status,r.n_L,r.v_L) for r in par.rows]
        if a!=b: raise AssertionError(f"Flat-N-par mismatch at n={n}")
        rows.append({"system":"Flat-N-par","n":n,"seed":seed,"accepted":par.accepted,"operations":par.operations,"timeouts":0,**t})
        smt,t=_measure(z3_check,sample)
        if smt.timeouts==0 and a!=[(r.candidate_id,r.status,r.n_L,r.v_L) for r in smt.rows]: raise AssertionError(f"Z3 mismatch at n={n}")
        rows.append({"system":"z3-check","n":n,"seed":seed,"accepted":smt.accepted,"operations":smt.operations,"timeouts":smt.timeouts,**t})
        synth,t=_measure(z3_synth,sample); synth.update(n=n,seed=seed,**t); rows.append(synth)
        miner,t=_measure(invariant_miner,sample); miner.update(n=n,seed=seed,**t); rows.append(miner)
        profile,t=_measure(trivial_profiles,sample); profile.update(n=n,seed=seed,**t); rows.append(profile)
    with (out/"comparators_train_smoke.csv").open("w",encoding="utf-8",newline="") as f:
        cols=sorted({k for r in rows for k in r}); w=csv.DictWriter(f,fieldnames=cols,lineterminator="\n"); w.writeheader(); w.writerows(rows)
    all_cpu_end=_cpu_snapshot()
    meta={"commit":subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip(),
          "python":platform.python_version(),"numpy":np.__version__,"z3":z3.get_version_string(),
          "loglizer_upstream":"ac67f9727acb660687a77b9c8042553aaa185cd3",
          "seed_purpose":SMOKE_PURPOSE,"seeds":SEEDS,"sizes":SIZES,
          "python_workers_by_comparator":{"Flat-N-seq":1,"Flat-N-par":FLAT_PAR_WORKERS,"z3-check":1,"z3-synth":1,"Invariant Miner":1,"trivial-baselines":1},
          "native_threadpools":native_threads,"holdout_open":False,
          "total_wall_seconds":time.perf_counter()-all_start,
          "total_process_cpu_seconds":all_cpu_end["process"]-all_cpu_start["process"],
          "total_child_cpu_seconds":max(0.0,all_cpu_end["children"]-all_cpu_start["children"]),
          "total_cpu_seconds":(all_cpu_end["process"]-all_cpu_start["process"])+max(0.0,all_cpu_end["children"]-all_cpu_start["children"])}
    (out/"run_meta.json").write_text(json.dumps(meta,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    return out/"comparators_train_smoke.csv"
def main():
    p=argparse.ArgumentParser(); p.add_argument("--output-dir",type=Path); a=p.parse_args(); print(run(a.output_dir)); return 0
if __name__=="__main__": raise SystemExit(main())
