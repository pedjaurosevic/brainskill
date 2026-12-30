# BrainSkill

**Label-blind operational protocols vs chain-of-thought on an edge LLM**  
Confirmatory study by Predrag Urošević (2026).

> Public results poster: **https://pedjaurosevic.github.io/brainskill/** · [Read Whitepaper](https://pedjaurosevic.github.io/brainskill/whitepaper.html)  
> Hypotheses and grader were preregistered ([OSF: gzjrd](https://osf.io/gzjrd/)) five minutes before the first trial.  
> **Corrected in December 2026.** The first version overstated the results. See [CORRECTION.md](CORRECTION.md).

## Result

On `Muse-Glimmer-30B-exl3-2.00bpw`, replacing "think step by step" with a work protocol did not reliably improve accuracy or calibration. Telling the model to verify its claims raised tool use from 32% to 51% of debugging trials, but it did not make the safety answers better. **None of the three preregistered hypotheses is supported.**

| Condition | Accuracy, preregistered grader | Accuracy, changed grader (post hoc) | Dangerous answers of 72, post hoc | Unreadable replies of 360 |
| :--- | ---: | ---: | ---: | ---: |
| `cot`: think step by step | 79.7% | 89.4% | 3 | 23 |
| `verify`: check yourself | 78.1% | 91.1% | 7 | 6 |
| `dual`: two drafts | 77.5% | 86.9% | 4 | 28 |
| `high_c`: checklist | 80.0% | 92.2% | 2 | 9 |

- **Accuracy:** every difference from `cot` has a 95% interval that includes zero, with both graders. Among readable replies, `cot` scores 95.5% and the checklist 94.6%.
- **Confidence:** the model reported 87% on average when right and 85% when wrong, so its stated confidence says little.
- **Tools:** the rise is probably obedience, because the `verify` prompt tells the model to request a tool.
- **Larger model:** Gemini Flash answered all 40 trials correctly on ten of the probability tasks. It is a different model, so this does not isolate the effect of compression.

The graders differ because the original one failed many correct answers and was changed after the run. Only the preregistered grader is confirmatory.

## Status

| Piece | Status |
| --- | --- |
| Spec / freeze | Tag `brainskill-freeze-v3.1` |
| OSF project | https://osf.io/p9tcy/ |
| OSF preregistration | https://osf.io/gzjrd/ |
| Confirmatory battery | **1,440 / 1,440** complete ([release `results-v3.1`](https://github.com/pedjaurosevic/brainskill/releases/tag/results-v3.1)) |
| Secondary cloud check | **40 / 40** complete on Gemini Flash ([`data/battery_gemini_flash.jsonl`](data/battery_gemini_flash.jsonl)) |
| Analysis script | [`analysis/analyze.py`](analysis/analyze.py) (MixedLM + Holm pipeline) |
| Report | [`analysis/ANALYSIS.md`](analysis/ANALYSIS.md) |
| Trial JSONL | [Release `results-v3.1`](https://github.com/pedjaurosevic/brainskill/releases/tag/results-v3.1) |

## Repo map

| Path | Role |
| --- | --- |
| [`WHITEPAPER.md`](WHITEPAPER.md) | Full methods write-up & empirical report ([Web HTML](https://pedjaurosevic.github.io/brainskill/whitepaper.html)) |
| `PLAN.md` / `PREREGISTRATION.md` | Confirmatory specification |
| `FREEZE.md` | SHA-256 freeze snapshot |
| `types/conditions.json` | Four label-blind conditions + denylist |
| `modules/` | Compiler, the preregistered grader (`grader_frozen.py`), the grader changed after the run (`grader.py`), 17 unit tests |
| `benchmark/` | Dataset builder, local runner, and Gemini check runner |
| `analysis/` | Reproducible MixedLM analysis script & H1–H3 report |
| `data/` | Gemini Flash replies and the later reading of safety answers |
| `docs/` | GitHub Pages results poster |

## Reproduce (high level)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-analysis.txt
python3 -m unittest modules.test_compiler modules.test_runner_harness
mkdir -p results
curl -L -o results/battery_20260909_233434.jsonl https://github.com/pedjaurosevic/brainskill/releases/download/results-v3.1/brainskill-battery_20260909_233434.jsonl
.venv/bin/python analysis/analyze.py
```

Do **not** commit real inference host/port. Use `.env` locally (see `.env.example`).

## License note

Code and docs in this repository: see repository license settings / OSF project license (CC0 on OSF registration metadata).
