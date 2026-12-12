from experiments.m7_comparators import flat_n_par,trivial_profiles,z3_check
from experiments.m7_encoder import encode_sample
from experiments.m7_data import SourceBlock
from experiments.m7_flat import FlatNSeq

def test_flat_n_par_matches_flat_n_seq():
    sample=encode_sample([SourceBlock("a",("E1","E2","E1"),"train"),SourceBlock("b",("E1","E3"),"train"),SourceBlock("c",("E4",),"train")])
    seq=FlatNSeq().mine(sample); par=flat_n_par(sample)
    assert [(r.candidate.candidate_id,r.status,r.n_L,r.v_L) for r in seq.records]==[(r.candidate_id,r.status,r.n_L,r.v_L) for r in par.rows]

def test_trivial_profiles_use_only_the_supplied_training_sample():
    sample=encode_sample([SourceBlock("opaque",("E1","E1"),"train")])
    profile=trivial_profiles(sample)
    assert profile["events_seen"]==1 and profile["unique_count_vectors"]==1

def test_z3_check_matches_flat_n_seq_on_tiny_training_sample():
    sample=encode_sample([SourceBlock("a",("E1","E2","E1"),"train"),SourceBlock("b",("E1","E3"),"train")])
    seq=FlatNSeq().mine(sample); smt=z3_check(sample)
    assert smt.timeouts==0
    assert [(r.candidate.candidate_id,r.status,r.n_L,r.v_L) for r in seq.records]==[(r.candidate_id,r.status,r.n_L,r.v_L) for r in smt.rows]
