# Cellular Cognitive Network (CCN)

Would a program learn more reliable rules from server logs if small cooperating programs shared the work? On Hadoop logs, the cellular and conventional programs selected the same rules from each training sample. When three checking cells were disabled, the cellular program withheld every accepted rule.

**Project paused.** The main claim failed the [preregistered 2× kill rule](docs/M7_PLAN.md). Keeping the claim required at least a twofold advantage over a matched conventional program on the cost of withdrawing rules, resilience to faults, or work along the longest execution path. None of those matched comparisons was completed, so the study established neither an advantage nor equivalence.

[Paper (PDF)](paper/Muni_Dandu_2026_EGCRN_HDFS_Evaluation.pdf) · [LaTeX source](paper/main.tex) · [Hadoop results and limitations](docs/M7_REPORT.md) · [Claim audit](paper/CLAIM_AUDIT.md)

## What the Hadoop study found

- **Rule validity.** With 64,000 normal training blocks, 998/1,008 evaluable rule outcomes (99.01%) held on later normal blocks across five samples. Counting each rule once, 201/203 held. The same two rules accounted for all ten failures.
- **Faults.** In [ten trials on one sample](docs/M7_STEP6B_REPORT.md), disabling 3 of 28 checking cells suppressed all 229 accepted rules every time. No new rules were accepted. The program required every partition to finish before releasing any decision.
- **Anomaly detection.** Flagging blocks that violated a rule gave precision 0.9898 and F1 0.9467. Both flat programs used the same predictions. Simply flagging previously unseen event-count vectors scored higher (F1 0.9759).
- **Acceptance gate.** The [follow-up comparison](docs/M7_GATE_ABLATION_NOTE.md) was inconclusive. On calibration data, a post-hoc alternative requiring 98% support and at least 12,433 informative blocks averaged [291.4 rules, rule precision 0.8238 and anomaly F1 0.8731](results/m7/gate_ablation/posthoc_fixed_floor/summary.csv). It changed both the violation tolerance and the statistical test.

[Z3](docs/M7_STEP6_REPORT.md) checked sums of flags computed in Python. It reused the Python acceptance test, so the rule definitions and statistical formula received no independent verification from Z3.

Earlier algebra studies covered [lookup and composition](docs/M4_REPORT.md), [testing a supplied law](docs/M5_REPORT.md) and [calibrating a fixed set of laws](docs/M6_REPORT.md). They did not establish open-ended rule discovery.

## Reproducing the checks

The HDFS holdout is sealed. Leave `M7_OPEN_HOLDOUT` unset. The tests need no raw HDFS data. In a fresh Python 3.11 environment at the repository root, follow the [CPU workflow](.github/workflows/tests.yml). The [recorded environment](results/m7/environment.txt) lists the study dependencies.

```sh
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m pytest -v
```

Protocol history includes the [original plan](docs/M7_PLAN.md) (`71390cf`), dataset lock (`281ddcb`), sampled Z3 amendment (`f4bd3c5`), [final preregistration](docs/M7_STEP7_PREREGISTRATION.md) (`0667beb`), frozen training outputs (`570a211`) and verdict (`e4a509c`).

## Author and AI use

Muni Bhupathi Reddy Dandu designed the study and preregistered criteria, verified the references and reported numbers, and takes responsibility for the claims. Under the author's direction, OpenAI Codex assisted with implementation, experiment execution, artifact auditing and drafting from committed reports. Claude, Gemini and Antigravity assisted with protocol critique, manuscript review and bibliographic checks.
