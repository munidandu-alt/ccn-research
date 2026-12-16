# Cellular Cognitive Network (CCN)

Can a network of small, cooperating programs learn more reliable rules from server logs? One example is a rule that says whenever event A appears in the log for a storage block, event B should also appear.

**The study did not establish an advantage for the cellular design.** Across 15 training samples from the Hadoop Distributed File System (HDFS), the cellular program and two conventional implementations made the same decisions about which rules to accept. A simpler baseline achieved a higher anomaly detection F1 score.

[Paper (PDF)](paper/Muni_Dandu_2026_EGCRN_HDFS_Evaluation.pdf) · [LaTeX source](paper/main.tex) · [Hadoop results and limitations](docs/M7_REPORT.md) · [Claim audit](paper/CLAIM_AUDIT.md)

## Why the project is paused

The [preregistered stopping rule](docs/M7_PLAN.md) required at least a twofold advantage over a matched conventional program in the cost of withdrawing rules, resilience to faults or work along the longest execution path. The study did not complete any of those matched comparisons. Agreement on which rules to accept leaves the performance question open.

## What the Hadoop study found

- **Rule validity.** With 64,000 normal training blocks, 998/1,008 evaluable rule outcomes (99.01%) held on later normal blocks across five samples. Counting each rule once, 201/203 held. The same two rules accounted for all ten failures.
- **Faults.** In [ten trials on one sample](docs/M7_STEP6B_REPORT.md), disabling 3 of 28 checking cells suppressed all 229 accepted rules every time. No new rules were accepted. The program required every partition to finish before releasing any decision.
- **Anomaly detection.** Flagging blocks that violated a rule gave precision 0.9898 and F1 0.9467. Both conventional programs made the same predictions. Simply flagging previously unseen event-count vectors scored higher (F1 0.9759).
- **Acceptance gate.** The [follow-up comparison](docs/M7_GATE_ABLATION_NOTE.md) was inconclusive. On calibration data, a post-hoc alternative requiring 98% support and at least 12,433 informative blocks averaged [291.4 rules, rule precision 0.8238 and anomaly F1 0.8731](results/m7/gate_ablation/posthoc_fixed_floor/summary.csv). It changed both the violation tolerance and the statistical test.

[Z3](docs/M7_STEP6_REPORT.md) checked sums of flags computed in Python. It reused the Python acceptance test, so the rule definitions and statistical formula received no independent verification from Z3.

Earlier algebra studies covered [lookup and composition](docs/M4_REPORT.md), [testing a supplied law](docs/M5_REPORT.md) and [calibrating a fixed set of laws](docs/M6_REPORT.md). They did not establish open-ended rule discovery.

## Run the tests

Leave `M7_OPEN_HOLDOUT` unset. The [registered evaluation](docs/M7_STEP7_PREREGISTRATION.md) used a single holdout opening. The test suite needs no raw HDFS data and does not repeat that evaluation. In a fresh Python 3.11 environment at the repository root, follow the [CPU workflow](.github/workflows/tests.yml). The [recorded environment](results/m7/environment.txt) lists the study dependencies.

```sh
python -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
python -m pytest -v
```

Review the [frozen training artifact log](results/m7/step7/TRAINING_ARTIFACT_LOG.md) and [committed evaluation summaries](results/m7/step7/) to trace the reported numbers.

Protocol history includes the [original plan](docs/M7_PLAN.md) (`71390cf`), dataset lock (`281ddcb`), sampled Z3 amendment (`f4bd3c5`), [final preregistration](docs/M7_STEP7_PREREGISTRATION.md) (`0667beb`), frozen training outputs (`570a211`) and verdict (`e4a509c`).

## Author and AI use

Muni Bhupathi Reddy Dandu designed the study and preregistered criteria, verified the references and reported numbers, and takes responsibility for the claims. Under the author's direction, OpenAI Codex assisted with implementation, experiment execution, artifact auditing and drafting from committed reports. Claude, Gemini and Antigravity assisted with protocol critique, manuscript review and bibliographic checks.
