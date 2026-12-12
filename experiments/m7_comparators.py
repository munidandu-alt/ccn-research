from __future__ import annotations
import contextlib, io, time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import numpy as np, z3
from experiments.m7_acceptance import acceptance_test
from experiments.m7_constants import CANDIDATE_COUNT, EVENT_IDS
from experiments.m7_encoder import EncodedBlock
from experiments.m7_fast_flat import FastFlat
from experiments.m7_grammar import generate_candidates
from experiments.m7_numpy_flat import NumpyFlat

@dataclass(frozen=True)
class Row:
    candidate_id: str
    status: str
    n_L: int
    v_L: int
    timed_out: bool = False

@dataclass(frozen=True)
class Result:
    system: str
    rows: tuple[Row, ...]
    operations: int
    timeouts: int = 0
    attempted: int = 0
    interrupted: bool = False
    @property
    def accepted(self):
        return sum(r.status == "ACCEPTED" for r in self.rows)

def _rows(candidates, pairs):
    out=[]
    for c,(n,v) in zip(candidates,pairs,strict=True):
        d=acceptance_test(n,v); s="ACCEPTED" if d.accepted else "REJECTED" if n else "PENDING"
        out.append(Row(c.candidate_id,s,n,v))
    return tuple(out)

def flat_n_par(sample, workers=16):
    candidates=generate_candidates(); counts,first=NumpyFlat.arrays_from_encoded(sample)
    shards=[tuple(range(w,len(candidates),workers)) for w in range(workers)]
    def work(indices):
        result=[]
        for i in indices:
            info,bad=FastFlat._masks(candidates[i],counts,first)
            result.append((i,int(np.count_nonzero(info)),int(np.count_nonzero(info & bad))))
        return result
    with ThreadPoolExecutor(max_workers=workers) as pool: parts=list(pool.map(work,shards))
    merged=[None]*len(candidates)
    for part in parts:
        for i,n,v in part: merged[i]=(n,v)
    if any(x is None for x in merged): raise AssertionError("missing candidate in merge")
    pairs=tuple(merged)
    ops=int(np.count_nonzero(counts))+sum(n for n,v in pairs)+workers*len(candidates)
    return Result("Flat-N-par",_rows(candidates,pairs),ops)

def z3_check(sample, timeout_ms=10_000, continue_check=None):
    if not isinstance(timeout_ms, int) or timeout_ms < 1:
        raise ValueError("timeout_ms must be a positive integer")
    candidates=generate_candidates()
    if len(candidates)!=CANDIDATE_COUNT: raise AssertionError("grammar size changed")
    z3.set_param(memory_max_size=2048)
    out=[]; timeouts=0; ops=0; attempted=0; interrupted=False
    for i,c in enumerate(candidates):
        if continue_check is not None and not continue_check():
            out.extend(Row(candidate.candidate_id,"PENDING",0,0) for candidate in candidates[i:])
            interrupted=True
            break
        attempted+=1
        info=[bool(c.informative(b)) for b in sample]
        bad=[x and bool(c.violates(b)) for b,x in zip(sample,info,strict=True)]
        nv,vv=z3.Int(f"m7_n_{i}"),z3.Int(f"m7_v_{i}")
        solver=z3.Solver(); solver.set(timeout=timeout_ms,random_seed=0)
        solver.add(nv==z3.Sum([z3.If(z3.BoolVal(x),1,0) for x in info]))
        solver.add(vv==z3.Sum([z3.If(z3.BoolVal(x),1,0) for x in bad]))
        check=solver.check(); ops+=2*len(sample)+1
        if check!=z3.sat:
            out.append(Row(c.candidate_id,"PENDING",0,0,True)); timeouts+=1; continue
        model=solver.model(); n=model.eval(nv).as_long(); v=model.eval(vv).as_long()
        d=acceptance_test(n,v); status="ACCEPTED" if d.accepted else "REJECTED" if n else "PENDING"
        out.append(Row(c.candidate_id,status,n,v)); del model,solver
    return Result("z3-check",tuple(out),ops,timeouts,attempted,interrupted)

def z3_synth(sample):
    counts,_=NumpyFlat.arrays_from_encoded(sample); z3.set_param(memory_max_size=2048)
    coeff=[z3.Int(f"m7_a_{i}") for i in range(29)]
    solver=z3.Solver(); solver.set(timeout=60000,random_seed=0)
    solver.add(*[z3.And(x>=-3,x<=3) for x in coeff])
    nz=[z3.If(x!=0,1,0) for x in coeff]
    solver.add(z3.Sum(nz)>=2,z3.Sum(nz)<=3)
    solver.add(*[z3.Sum([coeff[j]*int(v) for j,v in enumerate(row) if v])==0 for row in counts if np.any(row)])
    found=accepted=calls=0; state="solution_cap"; start=time.perf_counter()
    while found<500:
        check=solver.check(); calls+=1
        if check==z3.unsat: state="unsat"; break
        if check!=z3.sat: state="timeout_or_unknown"; break
        model=solver.model(); vec=tuple(model.eval(x,model_completion=True).as_long() for x in coeff)
        ids=[i for i,x in enumerate(vec) if x]; info=np.any(counts[:,ids]!=0,axis=1)
        values=counts[:,ids]@np.asarray([vec[i] for i in ids],dtype=np.int64)
        n=int(np.count_nonzero(info)); v=int(np.count_nonzero(info&(values!=0)))
        accepted+=int(acceptance_test(n,v).accepted); found+=1
        solver.add(z3.Or(*[x!=y for x,y in zip(coeff,vec,strict=True)]))
    return {"system":"z3-synth","solutions":found,"accepted":accepted,"calls":calls,"state":state,
            "operations":int(counts.size*max(1,found)),"wall_seconds":time.perf_counter()-start}

def invariant_miner(sample):
    from experiments.vendor.loglizer.models import InvariantsMiner
    counts,_=NumpyFlat.arrays_from_encoded(sample); model=InvariantsMiner(); start=time.perf_counter()
    with contextlib.redirect_stdout(io.StringIO()): model.fit(counts)
    return {"system":"Invariant Miner","invariants":len(model.invariants_dict or {}),
            "operations":int(counts.size),"wall_seconds":time.perf_counter()-start}

def trivial_profiles(sample):
    seen={e for b in sample for e in EVENT_IDS if b.count(e)}
    vectors={b._counts for b in sample}
    return {"system":"trivial-baselines","events_seen":len(seen),"unique_count_vectors":len(vectors),
            "operations":len(sample)*len(EVENT_IDS)}
