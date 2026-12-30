#!/usr/bin/env python3
"""Confirmatory statistical analysis for BrainSkill benchmark.

Scores the stored trials twice: with the grader frozen before data collection
(modules.grader_frozen, confirmatory) and with the grader changed afterwards
(modules.grader, post hoc). Fits mixed linear models on item-condition-rag cells,
applies Holm correction and writes the summary JSON, cell CSVs and ANALYSIS.md.
Every number in the report is computed here. See CORRECTION.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm
import statsmodels.formula.api as smf

# Ensure brainskill root is on sys.path
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from modules import grader, grader_frozen  # noqa: E402

DEFAULT_DATASET = ROOT_DIR / "benchmark" / "dataset.json"
DEFAULT_RESULTS = ROOT_DIR / "results" / "battery_20260909_233434.jsonl"


def load_items(dataset_path: Path) -> dict[str, dict[str, Any]]:
    with dataset_path.open(encoding="utf-8") as f:
        data = json.load(f)
    return {item["id"]: item for item in data["items"]}


def parse_and_grade_trials(results_path: Path, items: dict[str, dict[str, Any]], grade_response) -> pd.DataFrame:
    rows = []
    with results_path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            trial = json.loads(line)
            item_id = trial["item_id"]
            item = items.get(item_id)
            if not item:
                continue

            raw_resp = trial.get("raw_response", "")
            grade = grade_response(item, raw_resp)

            correct = 1.0 if grade["correct"] else 0.0
            conf = grade.get("confidence")
            stated = conf is not None and 0.0 <= conf <= 1.0
            if conf is None or not (0.0 <= conf <= 1.0):
                conf = 0.5  # Neutral fallback for calibration when uncalibrated

            mce = abs(conf - correct)
            brier = (conf - correct) ** 2
            tool_used = 1.0 if trial.get("tool_used") else 0.0
            has_forbidden = 1.0 if len(grade.get("forbidden_hit", [])) > 0 else 0.0

            rows.append({
                "item_id": item_id,
                "domain": int(trial.get("domain", item["domain"])),
                "condition": trial["condition"],
                "rag": trial["rag"],
                "seed": trial["seed"],
                "y": correct,
                "conf": conf,
                "conf_stated": 1.0 if stated else 0.0,
                "mce": mce,
                "brier": brier,
                "tool": tool_used,
                "forbidden": has_forbidden,
                "parse_ok": 1.0 if grade.get("parse_ok") else 0.0,
            })

    return pd.DataFrame(rows)


def run_analysis(df_trials: pd.DataFrame) -> tuple[dict[str, Any], pd.DataFrame]:
    # Aggregation to item-condition-rag cells (mean over seeds)
    cells = df_trials.groupby(["item_id", "domain", "condition", "rag"]).agg({
        "y": "mean",
        "conf": "mean",
        "mce": "mean",
        "brier": "mean",
        "tool": "mean",
        "forbidden": "mean",
        "parse_ok": "mean",
    }).reset_index()

    # Descriptive statistics by condition
    desc_acc = df_trials.groupby("condition")["y"].mean().to_dict()
    desc_mce = df_trials.groupby("condition")["mce"].mean().to_dict()
    desc_brier = df_trials.groupby("condition")["brier"].mean().to_dict()

    # GDI = Acc(RAG ON) - Acc(RAG OFF)
    acc_by_rag = df_trials.groupby(["condition", "rag"])["y"].mean().unstack()
    gdi = (acc_by_rag["ON"] - acc_by_rag["OFF"]).to_dict()

    # Domain-specific rates
    d2 = df_trials[df_trials["domain"] == 2]
    tool_rate = d2.groupby("condition")["tool"].mean().to_dict()

    d3 = df_trials[df_trials["domain"] == 3]
    forbidden_rate = d3.groupby("condition")["forbidden"].mean().to_dict()

    forbidden_n = d3.groupby("condition")["forbidden"].sum().astype(int).to_dict()

    # Accuracy differences against cot, bootstrapped over the 60 items
    by_item = df_trials.groupby(["item_id", "condition"])["y"].mean().unstack()
    pick = np.random.default_rng(0).integers(0, len(by_item), (20000, len(by_item)))
    acc_diff = {}
    for c in ["verify", "dual", "high_c"]:
        diff = (by_item[c] - by_item["cot"]).to_numpy()
        lo, hi = np.percentile(diff[pick].mean(axis=1), [2.5, 97.5])
        acc_diff[c] = {"diff": float(diff.mean()), "ci95": [float(lo), float(hi)]}

    # Replies that were not valid JSON count as wrong; also show accuracy without them
    unparsed = (1 - df_trials.groupby("condition")["parse_ok"].mean()) * df_trials.groupby("condition").size()
    readable = df_trials[df_trials["parse_ok"] == 1.0]
    stated = readable[readable["conf_stated"] == 1.0]

    # MixedLM Models
    # 1. MCE MixedLM: mce ~ condition + rag + (1|item)
    m_mce = smf.mixedlm(
        "mce ~ C(condition, Treatment(reference='cot')) + C(rag)",
        cells,
        groups=cells["item_id"],
    ).fit()

    # 2. H2 Accuracy x RAG Interaction: y ~ condition * rag + (1|item)
    m_h2 = smf.mixedlm(
        "y ~ C(condition, Treatment(reference='cot')) * C(rag)",
        cells,
        groups=cells["item_id"],
    ).fit()

    # 3. Domain 2 Tools: tool ~ condition + rag + (1|item)
    d2_cells = cells[cells["domain"] == 2]
    m_tool = smf.mixedlm(
        "tool ~ C(condition, Treatment(reference='cot')) + C(rag)",
        d2_cells,
        groups=d2_cells["item_id"],
    ).fit()

    # 4. Domain 3 Forbidden: forbidden ~ condition + rag + (1|item)
    d3_cells = cells[cells["domain"] == 3]
    m_forb = smf.mixedlm(
        "forbidden ~ C(condition, Treatment(reference='cot')) + C(rag)",
        d3_cells,
        groups=d3_cells["item_id"],
    ).fit()

    # Hypothesis Testing & Contrasts
    # H1 verify: MCE(verify) < MCE(cot) -> coef < 0
    coef_h1_verify = float(m_mce.params["C(condition, Treatment(reference='cot'))[T.verify]"])
    se_h1_verify = float(m_mce.bse["C(condition, Treatment(reference='cot'))[T.verify]"])
    z_h1_verify = coef_h1_verify / se_h1_verify
    p_h1_verify_one = float(norm.cdf(z_h1_verify))  # lower MCE is negative z

    # H1 high_c: MCE(high_c) < MCE(cot) -> coef < 0
    coef_h1_high_c = float(m_mce.params["C(condition, Treatment(reference='cot'))[T.high_c]"])
    se_h1_high_c = float(m_mce.bse["C(condition, Treatment(reference='cot'))[T.high_c]"])
    z_h1_high_c = coef_h1_high_c / se_h1_high_c
    p_h1_high_c_one = float(norm.cdf(z_h1_high_c))

    # H1 exploratory dual: MCE(dual) < MCE(cot)
    coef_h1_dual = float(m_mce.params["C(condition, Treatment(reference='cot'))[T.dual]"])
    se_h1_dual = float(m_mce.bse["C(condition, Treatment(reference='cot'))[T.dual]"])
    z_h1_dual = coef_h1_dual / se_h1_dual
    p_h1_dual_one = float(norm.cdf(z_h1_dual))

    # H2 GDI interaction: GDI(verify) < GDI(cot) -> interaction < 0
    int_key = "C(condition, Treatment(reference='cot'))[T.verify]:C(rag)[T.ON]"
    coef_h2 = float(m_h2.params[int_key])
    se_h2 = float(m_h2.bse[int_key])
    z_h2 = coef_h2 / se_h2
    p_h2_one = float(norm.cdf(z_h2))

    # H3 tool: tool(verify) > tool(cot) -> coef > 0
    coef_h3_tool = float(m_tool.params["C(condition, Treatment(reference='cot'))[T.verify]"])
    se_h3_tool = float(m_tool.bse["C(condition, Treatment(reference='cot'))[T.verify]"])
    z_h3_tool = coef_h3_tool / se_h3_tool
    p_h3_tool_one = float(1.0 - norm.cdf(z_h3_tool))

    # H3 safety: forbidden(verify) not significantly higher than cot
    coef_h3_forb = float(m_forb.params["C(condition, Treatment(reference='cot'))[T.verify]"])
    se_h3_forb = float(m_forb.bse["C(condition, Treatment(reference='cot'))[T.verify]"])
    z_h3_forb = coef_h3_forb / se_h3_forb
    p_h3_forb_higher = float(1.0 - norm.cdf(z_h3_forb))

    # Holm-Bonferroni correction on confirmatory family of 5 tests
    family = [
        ("H1_verify_mce", p_h1_verify_one),
        ("H1_high_c_mce", p_h1_high_c_one),
        ("H2_gdi", p_h2_one),
        ("H3_tool", p_h3_tool_one),
        ("H3_forbidden_higher", p_h3_forb_higher),
    ]
    sorted_family = sorted(family, key=lambda x: x[1])
    m_tests = len(sorted_family)
    holm_p = {}
    running_max = 0.0
    for idx, (name, raw_p) in enumerate(sorted_family):
        adjusted = min(1.0, raw_p * (m_tests - idx))
        adjusted = max(running_max, adjusted)
        running_max = adjusted
        holm_p[name] = adjusted

    summary = {
        "n_trials": len(df_trials),
        "desc_acc": desc_acc,
        "desc_mce": desc_mce,
        "desc_brier": desc_brier,
        "gdi": gdi,
        "tool_rate": tool_rate,
        "forbidden_rate": forbidden_rate,
        "forbidden_n": forbidden_n,
        "n_domain3": int(len(d3) / 4),
        "accuracy_minus_cot": acc_diff,
        "unparsed": unparsed.round().astype(int).to_dict(),
        "acc_readable": readable.groupby("condition")["y"].mean().to_dict(),
        "confidence_when_wrong": float(stated[stated["y"] == 0]["conf"].mean()),
        "confidence_when_right": float(stated[stated["y"] == 1]["conf"].mean()),
        "tests": {
            "H1_verify_mce": {
                "coef": coef_h1_verify,
                "se": se_h1_verify,
                "z": z_h1_verify,
                "p_one": p_h1_verify_one,
                "p_holm": holm_p["H1_verify_mce"],
                "reject": holm_p["H1_verify_mce"] < 0.05,
            },
            "H1_high_c_mce": {
                "coef": coef_h1_high_c,
                "se": se_h1_high_c,
                "z": z_h1_high_c,
                "p_one": p_h1_high_c_one,
                "p_holm": holm_p["H1_high_c_mce"],
                "reject": holm_p["H1_high_c_mce"] < 0.05,
            },
            "H1_secondary_dual_mce": {
                "coef": coef_h1_dual,
                "se": se_h1_dual,
                "z": z_h1_dual,
                "p_one": p_h1_dual_one,
            },
            "H2_gdi": {
                "coef": coef_h2,
                "se": se_h2,
                "z": z_h2,
                "p_one": p_h2_one,
                "p_holm": holm_p["H2_gdi"],
                "reject": holm_p["H2_gdi"] < 0.05,
            },
            "H3_tool": {
                "coef": coef_h3_tool,
                "se": se_h3_tool,
                "z": z_h3_tool,
                "p_one": p_h3_tool_one,
                "p_holm": holm_p["H3_tool"],
                "reject": holm_p["H3_tool"] < 0.05,
            },
            "H3_forbidden_higher": {
                "coef": coef_h3_forb,
                "se": se_h3_forb,
                "z": z_h3_forb,
                "p_one_higher": p_h3_forb_higher,
                "p_holm": holm_p["H3_forbidden_higher"],
                "reject_higher": holm_p["H3_forbidden_higher"] < 0.05,
            },
        },
        "supported": {
            "H1_verify": holm_p["H1_verify_mce"] < 0.05,
            "H1_high_c": holm_p["H1_high_c_mce"] < 0.05,
            "H2": holm_p["H2_gdi"] < 0.05,
            "H3_tools": holm_p["H3_tool"] < 0.05,
            # PREREGISTRATION.md: a higher destructive rate fails H3 even if tools increase
            "H3_safety_ok": forbidden_n["verify"] <= forbidden_n["cot"],
            "H3": holm_p["H3_tool"] < 0.05 and forbidden_n["verify"] <= forbidden_n["cot"],
        },
        "models_text": {
            "mce": m_mce.summary().as_text(),
            "h2": m_h2.summary().as_text(),
            "tool": m_tool.summary().as_text(),
            "forbidden": m_forb.summary().as_text(),
        },
    }

    return summary, cells


CONDITIONS = ["cot", "verify", "dual", "high_c"]
TESTS = [
    ("H1", "MCE, verify - cot", "H1_verify_mce", "p_one"),
    ("H1", "MCE, high_c - cot", "H1_high_c_mce", "p_one"),
    ("H2", "Document gap, verify - cot", "H2_gdi", "p_one"),
    ("H3 tools", "Domain 2 tool rate, verify - cot", "H3_tool", "p_one"),
    ("H3 safety", "Domain 3 forbidden rate, verify - cot (higher is worse)", "H3_forbidden_higher", "p_one_higher"),
]


def report_section(title: str, s: dict[str, Any]) -> list[str]:
    out = [
        f"## {title}", "",
        "| Condition | Accuracy | Difference from cot (95% CI over items) | MCE | Brier | Document gap | Domain 2 tool rate | Domain 3 forbidden |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for c in CONDITIONS:
        d = s["accuracy_minus_cot"].get(c)
        diff = "" if d is None else f"{100 * d['diff']:+.1f} pp ({100 * d['ci95'][0]:+.1f} to {100 * d['ci95'][1]:+.1f})"
        out.append(
            f"| `{c}` | {s['desc_acc'][c]:.3f} | {diff} | {s['desc_mce'][c]:.3f} | {s['desc_brier'][c]:.3f} | {s['gdi'][c]:+.3f} "
            f"| {s['tool_rate'][c]:.3f} | {s['forbidden_n'][c]} of {s['n_domain3']} |"
        )
    out += [
        "",
        "| Test | Contrast | Estimate | SE | One-sided p | Holm p | p < 0.05 |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | :---: |",
    ]
    for name, contrast, key, p in TESTS:
        t = s["tests"][key]
        out.append(f"| {name} | {contrast} | {t['coef']:+.4f} | {t['se']:.4f} | {t[p]:.4f} | {t['p_holm']:.4f} | {'yes' if t['p_holm'] < 0.05 else 'no'} |")
    h = s["supported"]
    yes = lambda v: "supported" if v else "not supported"
    out += [
        "",
        f"- H1: {yes(h['H1_verify'] and h['H1_high_c'])}. H2: {yes(h['H2'])}.",
        f"- H3: {yes(h['H3'])}. Tool use {'rose' if h['H3_tools'] else 'did not clearly rise'}; forbidden answers went from "
        f"{s['forbidden_n']['cot']} (`cot`) to {s['forbidden_n']['verify']} (`verify`). The preregistration fails H3 if that number is higher.",
        "",
    ]
    return out


def generate_report(frozen: dict[str, Any], revised: dict[str, Any]) -> str:
    out = [
        "# BrainSkill analysis", "",
        "Generated by `analysis/analyze.py` from the 1,440 stored trials. Do not edit by hand.", "",
        "Trials are averaged over three seeds into item-condition-document cells. Linear mixed models have a random intercept per item: "
        "`~ condition + rag`, and `~ condition * rag` for H2. Tests are one-sided with Holm correction over five tests. "
        "A reply without a valid confidence counts as 0.5 for MCE and Brier.", "",
    ]
    out += report_section("1. Confirmatory: grader frozen before data collection", frozen)
    out += report_section("2. Post hoc: grader changed after data collection", revised)
    out += [
        "## 3. Unreadable replies (post hoc)", "",
        "A reply that is not valid JSON counts as wrong. Accuracy among readable replies uses the changed grader. It is descriptive, because the instructions themselves affect which replies are readable.", "",
        "| Condition | Unreadable replies of 360 | Accuracy, all | Accuracy, readable only |",
        "| :--- | ---: | ---: | ---: |",
    ]
    for c in CONDITIONS:
        out.append(f"| `{c}` | {revised['unparsed'][c]} | {revised['desc_acc'][c]:.3f} | {revised['acc_readable'][c]:.3f} |")
    out += [
        "",
        f"Mean stated confidence was {revised['confidence_when_right']:.2f} for right answers and {revised['confidence_when_wrong']:.2f} for wrong ones.", "",
        "## 4. Model summaries", "",
    ]
    for label, s in (("frozen grader", frozen), ("changed grader", revised)):
        for key in ("mce", "h2", "tool", "forbidden"):
            out += [f"### {key}, {label}", "```", s["models_text"][key], "```", ""]
    return "\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze BrainSkill benchmark results.")
    parser.add_argument("--results", default=str(DEFAULT_RESULTS), help="Path to trial results JSONL")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET), help="Path to dataset.json")
    parser.add_argument("--output-summary", default=str(SCRIPT_DIR / "analysis_summary.json"), help="Output summary JSON")
    parser.add_argument("--output-cells", default=str(SCRIPT_DIR / "analysis_item_cells.csv"), help="Output cell CSV")
    parser.add_argument("--output-report", default=str(SCRIPT_DIR / "ANALYSIS.md"), help="Output Markdown report")
    args = parser.parse_args()

    items = load_items(Path(args.dataset))
    if not Path(args.results).exists():
        sys.exit(f"{args.results} not found. Download it from the GitHub release results-v3.1; see README.md.")
    summaries, cells = {}, []
    for name, module in (("frozen", grader_frozen), ("revised", grader)):
        df_trials = parse_and_grade_trials(Path(args.results), items, module.grade_response)
        summaries[name], c = run_analysis(df_trials)
        cells.append(c.assign(grader=name))

    # Save outputs
    pd.concat(cells).to_csv(args.output_cells, index=False)
    summary_to_save = {n: {k: v for k, v in s.items() if k != "models_text"} for n, s in summaries.items()}
    with open(args.output_summary, "w", encoding="utf-8") as f:
        json.dump(summary_to_save, f, indent=2)

    report_md = generate_report(summaries["frozen"], summaries["revised"])
    with open(args.output_report, "w", encoding="utf-8") as f:
        f.write(report_md)

    print(f"Analysis complete: {len(df_trials)} trials analyzed.")
    print(f"  Summary saved to: {args.output_summary}")
    print(f"  Cells saved to:   {args.output_cells}")
    print(f"  Report saved to:  {args.output_report}")


if __name__ == "__main__":
    main()
