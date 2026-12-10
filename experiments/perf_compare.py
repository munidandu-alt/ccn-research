"""Compare a perf-sprint run with the post-M6 baseline: invariant I1-I3 and P1-P3.

Usage::

    python -m experiments.perf_compare BASELINE.jsonl[.gz] CANDIDATE.jsonl[.gz]
"""
from __future__ import annotations

import gzip
import json
import sys
from collections import Counter

from experiments.perf_sprint import invariant_hash, query_id


def load(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def p1(records):
    rows = [r for r in records if r["suite"] == "heldout" and r["law_status"] == "ACCEPTED"]
    return sum(r["m5_ops"] for r in rows) / len(rows), len(rows)


def compare(base, cand):
    base_by_id = {query_id(r): r for r in base}
    cand_by_id = {query_id(r): r for r in cand}
    if set(base_by_id) != set(cand_by_id):
        raise SystemExit("query sets differ")
    i1 = i2 = i3 = 0
    transitions = Counter()
    for qid, b in base_by_id.items():
        c = cand_by_id[qid]
        if b["m5"][0] != "BUDGET_EXHAUSTED":
            i1 += b["m5"] != c["m5"]
            continue
        transitions[(c["m5"][0], tuple(b.get("cm_exact") or ()) == tuple(c["m5"]))] += 1
        if c["m5"][0] != "BUDGET_EXHAUSTED" and c["m5"] != b["cm_exact"]:
            i2 += 1
        if c["m5"][0] == "ANSWER" and (
                c["m5"] != b["cm_exact"]
                or (b["control"] == "none" and c["m5"][1] != b["truth"])):
            i3 += 1
    paired = [qid for qid, b in base_by_id.items()
              if b["suite"] == "heldout" and b["law_status"] == "ACCEPTED"
              and b["m5"][0] != "BUDGET_EXHAUSTED"]
    p1_paired_base = sum(base_by_id[q]["m5_ops"] for q in paired) / len(paired)
    p1_paired_cand = sum(cand_by_id[q]["m5_ops"] for q in paired) / len(paired)
    base_p1, n1 = p1(base)
    cand_p1, n2 = p1(cand)
    return {
        "I1_changed_non_BE": i1,
        "I2_BE_to_non_reference": i2,
        "I3_wrong_answers": i3,
        "BE_transitions": {f"{k[0]}{'=ref' if k[1] else ''}": v
                           for k, v in sorted(transitions.items())},
        "P1_base": round(base_p1, 1), "P1_cand": round(cand_p1, 1),
        "P1_ratio": round(base_p1 / cand_p1, 3), "P1_queries": (n1, n2),
        "P1_paired_non_BE_base": round(p1_paired_base, 1),
        "P1_paired_non_BE_cand": round(p1_paired_cand, 1),
        "P1_paired_ratio": round(p1_paired_base / p1_paired_cand, 3),
        "cp_search_ops_cand": sum(r.get("cp_search_ops", 0) for r in cand),
        "P2_base": sum(r["m5"][0] == "BUDGET_EXHAUSTED" for r in base),
        "P2_cand": sum(r["m5"][0] == "BUDGET_EXHAUSTED" for r in cand),
        "P3_ops_base": sum(r["m5_ops"] for r in base),
        "P3_ops_cand": sum(r["m5_ops"] for r in cand),
        "P3_ms_base": round(sum(r["m5_ms"] for r in base)),
        "P3_ms_cand": round(sum(r["m5_ms"] for r in cand)),
        "ticks_base": sum(r["m5_ticks"] for r in base),
        "ticks_cand": sum(r["m5_ticks"] for r in cand),
    }


def main():
    base, cand = load(sys.argv[1]), load(sys.argv[2])
    result = compare(base, cand)
    # The baseline hash covers baseline non-BE rows; restrict the candidate
    # to the same query ids so the two hashes are directly comparable.
    non_be = {query_id(r) for r in base if r["m5"][0] != "BUDGET_EXHAUSTED"}
    result["hash_base"] = invariant_hash([r for r in base if query_id(r) in non_be])
    result["hash_cand_on_base_non_BE"] = invariant_hash(
        [r for r in cand if query_id(r) in non_be])
    result["hash_equal"] = result["hash_base"] == result["hash_cand_on_base_non_BE"]
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
