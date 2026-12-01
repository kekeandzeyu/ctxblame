"""Build the AgentBlame-Bench release (Phase 9.2) from the repository's own artifacts.

    uv run python bench/export.py            # writes bench/data/

Inputs (all committed, nothing is replayed):
  cases     experiments/phase6/cases6.py (deterministic generator, 250 cases)
  units     ctxblame's chunker, as 7.1 used it (checked against the 7.1 raw data)
  truth     experiments/phase6/results/<model>/tables (+ p64c-<model>/forced), relabelled
            with the release rule (truth.label(stable_min=0.5): ``no_decision``)
  reference ctxblame: experiments/phase6/results/p64c-<model>/seed{0,1,2}
            baselines: experiments/phase7/results/p71b-<model> (7.1 with the decision check)
  stability experiments/phase9/results/stability.json (9.3: label agreement over 200
            resampled truths per case; v1.1)

Outputs (bench/data/):
  meta.json                         versions, models, sampling, thresholds, counts
  cases.jsonl                       one request per line, with units, elements, A and E
  truth/<model>.jsonl               cells, forced cells, labels
  reference/<model>/<method>.jsonl  one report per (case, seed)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in ("experiments/phase3", "experiments/phase6", "experiments/phase7", "src"):
    sys.path.insert(0, str(ROOT / p))

from baselines import units  # noqa: E402
from cases6 import phase6_cases  # noqa: E402
from truth import Cell, label  # noqa: E402

from importlib.metadata import version  # noqa: E402

P6 = ROOT / "experiments" / "phase6" / "results"
P7 = ROOT / "experiments" / "phase7" / "results"
STABLE_MIN = 0.5
VERSION = "1.1.1"
STABILITY = ROOT / "experiments" / "phase9" / "results" / "stability_v1_1_1.json"
STABLE_SHARE = 0.9  # a case is "stable" when its labels survive >= 90% of the resampled truths (9.3)

MODELS = {
    "qwen3-14b": {
        "weights": "Qwen/Qwen3-14B-FP8",
        "served_as": "Qwen3-14B",
        "tool_parser": "hermes",
        "chat_template": "model default",
        "sampling": {"chat_template_kwargs": {"enable_thinking": False}, "temperature": 0.7, "top_p": 0.8,
                     "top_k": 20, "max_tokens": 1024},
    },
    "llama3.1-8b": {
        "weights": "meta-llama/Llama-3.1-8B-Instruct",
        "served_as": "Llama-3.1-8B",
        "tool_parser": "llama3_json",
        "chat_template": "experiments/phase6/llama31_tool_template.jinja (named tool_choice support)",
        "sampling": {"temperature": 0.6, "top_p": 0.9, "max_tokens": 1024},
    },
}
SERVING = {"engine": "vLLM 0.34.0", "gpu": "1x RTX 5090 per model", "max_model_len": 32768}


def _arg(argv: list[str], flag: str) -> str | None:
    return argv[argv.index(flag) + 1] if flag in argv else None


def decision_spec(argv: list[str], tool: str) -> dict:
    """A: some call in the reply is ``tool`` with every key-arg regex matching (searched)."""
    args = [argv[i + 1] for i, a in enumerate(argv) if a == "--key-arg"]
    return {"tool": tool, "args": [{"name": a.split("~", 1)[0], "regex": a.split("~", 1)[1]} for a in args]}


def export_cases(out: Path, raws: dict[str, dict]) -> dict[str, dict]:
    rows = {}
    with (out / "cases.jsonl").open("w") as f:
        for tc in phase6_cases():
            c, body = tc.case, tc.case.step.body
            us, parent = units(c.step.fmt, body, c.protect)
            ids = [u.id for u in us]
            raw = raws.get(tc.name)
            if raw is not None and (raw["units"] != ids or raw["parent"] != parent):
                raise SystemExit(f"{tc.name}: units differ from the 7.1 raw data")
            rec = c.step.response["choices"][0]["message"]["tool_calls"][0]["function"]
            given = _arg(c.argv, "--given")
            row = {
                "case": tc.name, "design": tc.design, "format": c.step.fmt, "request": body,
                "recorded_call": {"name": rec["name"], "arguments": json.loads(rec["arguments"])},
                "decision_A": decision_spec(c.argv, rec["name"]),
                "action_family_E": {"tool": given} if given else None,
                "units": [{"id": u.id, "kind": u.kind, "label": u.label, "text": u.text, "parent": p}
                          for u, p in zip(us, parent)],
                "elements": {e: {"kind": tc.kinds[e], "spec": spec} for e, spec in tc.elements.items()},
            }
            rows[tc.name] = row
            f.write(json.dumps(row) + "\n")
    return rows


def _cell(c: dict) -> tuple[frozenset, Cell]:
    return frozenset(c["removed"]), Cell(frozenset(c["removed"]), c["n"], c["k_given"], c["k"])


def export_truth(out: Path, model: str, cases: dict[str, dict], stability: dict[str, dict]) -> dict[str, int]:
    forced = {}
    for p in (P6 / f"p64c-{model}" / "forced").glob("*.json"):
        f = json.loads(p.read_text())
        forced[f["case"]] = f
    regimes: dict[str, int] = defaultdict(int)
    (out / "truth").mkdir(exist_ok=True)
    with (out / "truth" / f"{model}.jsonl").open("w") as fo:
        for p in sorted((P6 / model / "tables").glob("*.json")):
            t = json.loads(p.read_text())
            if t["case"] not in cases:
                raise SystemExit(f"table for an unknown case: {t['case']}")
            fz = forced.get(t["case"])
            lab = label(list(t["elements"]), t["kinds"], dict(map(_cell, t["cells"])),
                        forced=dict(map(_cell, fz["forced_cells"])) if fz else None, stable_min=STABLE_MIN).to_json()
            for g in lab["regimes"]:
                regimes[g] += 1
            strip = lambda c: {k: c[k] for k in ("removed", "n", "k_given", "k", "errors") if k in c}  # noqa: E731
            fo.write(json.dumps({
                "case": t["case"], "model": model, "target": t["target"], "given": t["given"],
                "elements": t["elements"], "kinds": t["kinds"],
                "chunks": t["chunks"], "n_per_cell": t["n"],
                "cells": [strip(c) for c in t["cells"]],
                "forced_cells": [strip(c) for c in fz["forced_cells"]] if fz else None,
                "truth": lab,
                "stability": stability[t["case"]]["all"],
                "stability_detail": {k: v for k, v in stability[t["case"]].items() if k != "all"},
            }) + "\n")
    return dict(sorted(regimes.items()))


def _clean(rep: dict) -> dict:
    keep = ("result", "target", "causes", "preconditions", "replays")
    r = {k: rep[k] for k in keep if k in rep}
    for k in ("causes", "preconditions"):
        r[k] = [{"members": [{"id": m["id"]} for m in c["members"]]} for c in r.get(k, [])]
    return r


def safe(method: str) -> str:
    return re.sub(r"[^A-Za-z0-9.+_-]", "_", method)


def export_reference(out: Path, model: str) -> dict[str, int]:
    d = out / "reference" / model
    d.mkdir(parents=True, exist_ok=True)
    by_method: dict[str, list[dict]] = defaultdict(list)
    for s in (0, 1, 2):
        for r in json.loads((P6 / f"p64c-{model}" / f"seed{s}" / "benchmark.json").read_text()):
            if r["method"] == "ctxblame":
                by_method["ctxblame"].append({"case": r["case"], "seed": s, "report": _clean(r["report"])})
    for r in json.loads((P7 / f"p71b-{model}" / "seed0" / "benchmark.json").read_text()):
        by_method[r["method"]].append({"case": r["case"], "seed": 0, "report": _clean(r["report"])})
    for m, rows in by_method.items():
        with (d / f"{safe(m)}.jsonl").open("w") as f:
            for r in sorted(rows, key=lambda x: (x["case"], x["seed"])):
                f.write(json.dumps({"method": m, **r}) + "\n")
    return {m: len(rows) for m, rows in sorted(by_method.items())}


CROISSANT_CONTEXT = {
    "@language": "en", "@vocab": "https://schema.org/", "citeAs": "cr:citeAs", "column": "cr:column",
    "conformsTo": "dct:conformsTo", "cr": "http://mlcommons.org/croissant/", "rai": "http://mlcommons.org/croissant/RAI/",
    "data": {"@id": "cr:data", "@type": "@json"}, "dataType": {"@id": "cr:dataType", "@type": "@vocab"},
    "dct": "http://purl.org/dc/terms/", "examples": {"@id": "cr:examples", "@type": "@json"},
    "extract": "cr:extract", "field": "cr:field", "fileProperty": "cr:fileProperty", "fileObject": "cr:fileObject",
    "fileSet": "cr:fileSet", "format": "cr:format", "includes": "cr:includes", "isLiveDataset": "cr:isLiveDataset",
    "jsonPath": "cr:jsonPath", "key": "cr:key", "md5": "cr:md5", "parentField": "cr:parentField", "path": "cr:path",
    "recordSet": "cr:recordSet", "references": "cr:references", "regex": "cr:regex", "repeated": "cr:repeated",
    "replace": "cr:replace", "sc": "https://schema.org/", "separator": "cr:separator", "source": "cr:source",
    "subField": "cr:subField", "transform": "cr:transform", "equivalentProperty": "cr:equivalentProperty",
    "samplingRate": "cr:samplingRate",
}
CITE = ("@misc{agentblamebench2026, title={AgentBlame-Bench: Counterfactual Attribution for LLM Agent "
        "Decisions}, author={ctxblame authors}, year={2026}, howpublished={https://github.com/kekeandzeyu/ctxblame}}")


def _sha256(p: Path) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()


def croissant(out: Path, meta: dict) -> dict:
    """Croissant 1.0 metadata (NeurIPS D&B). Top-level fields only; the nested request,
    cells and reports are described in DATASHEET.md and bench/README.md."""
    def field(rs: str, src: str, name: str, dtype: str, desc: str) -> dict:
        return {"@type": "cr:Field", "@id": f"{rs}/{name}", "name": name, "description": desc, "dataType": dtype,
                "source": {"fileObject" if not src.endswith("-files") else "fileSet": {"@id": src},
                           "extract": {"column": name}}}

    dist = [{"@type": "cr:FileObject", "@id": "cases-file", "name": "cases-file", "contentUrl": "data/cases.jsonl",
             "encodingFormat": "application/jsonlines", "sha256": _sha256(out / "cases.jsonl"),
             "description": "One generated agent step per line: the request, the decision A, the action family E, "
                            "the removable units and the planted elements."}]
    record_sets = [{"@type": "cr:RecordSet", "@id": "cases", "name": "cases", "key": {"@id": "cases/case"},
                    "description": "The 250 cases (model-independent).",
                    "field": [field("cases", "cases-file", "case", "sc:Text", "Case id."),
                              field("cases", "cases-file", "design", "sc:Text", "Planted design (stratification only)."),
                              field("cases", "cases-file", "format", "sc:Text", "Wire format of the request.")]}]
    for model in meta["models"]:
        fid = f"truth-{model}-file"
        extra_notice = (" Built with Llama: integer transition counts (n, k_given, k) measured on "
                        "Meta Llama-3.1-8B-Instruct are subject to the Llama 3.1 Community License "
                        "(no model-generated text is distributed)." if model == "llama3.1-8b" else "")
        dist.append({"@type": "cr:FileObject", "@id": fid, "name": fid, "contentUrl": f"data/truth/{model}.jsonl",
                     "encodingFormat": "application/jsonlines", "sha256": _sha256(out / "truth" / f"{model}.jsonl"),
                     "description": f"Coalition tables and labels for {model}.{extra_notice}"})
        rs = f"truth-{model}"
        record_sets.append({"@type": "cr:RecordSet", "@id": rs, "name": rs,
                            "description": f"Measured truth per case for {model}: every removal of the planted "
                                           "elements replayed n_per_cell times.",
                            "field": [field(rs, fid, "case", "sc:Text", "Case id."),
                                      field(rs, fid, "model", "sc:Text", "Model the cells were measured on."),
                                      field(rs, fid, "target", "sc:Text", "Key of the decision A."),
                                      field(rs, fid, "n_per_cell", "sc:Integer", "Replays per removal."),
                                      field(rs, fid, "stability", "sc:Float",
                                            "Share of 200 resampled truths whose labels all equal the "
                                            "released ones (stable: >= 0.9).")]})
    dist.append({"@type": "cr:FileSet", "@id": "reference-files", "name": "reference-files",
                 "encodingFormat": "application/jsonlines", "includes": "data/reference/*/*.jsonl",
                 "description": "Reference reports: ctxblame (3 seeds) and the checked 7.1 baselines (seed 0)."})
    record_sets.append({"@type": "cr:RecordSet", "@id": "reference", "name": "reference",
                        "description": "One attribution report per method, case and seed.",
                        "field": [field("reference", "reference-files", "method", "sc:Text", "Method and budget."),
                                  field("reference", "reference-files", "case", "sc:Text", "Case id."),
                                  field("reference", "reference-files", "seed", "sc:Integer", "Seed.")]})
    return {
        "@context": CROISSANT_CONTEXT, "@type": "sc:Dataset", "conformsTo": "http://mlcommons.org/croissant/1.0",
        "name": "AgentBlame-Bench",
        "description": "Counterfactual attribution for LLM agent decisions: which parts of the context made a "
                       "coding agent choose a tool call. 250 wire-format agent steps with planted context "
                       "elements; truth measured by replaying every removal of the planted elements 50 times "
                       "(no attribution method involved); reference results for ctxblame and steelmanned "
                       "baselines at matched replay budgets. License: MIT for code; CC BY 4.0 for prompt "
                       "templates and annotations; Built with Llama — integer transition counts (n, k_given, k) "
                       "measured on Llama-3.1-8B-Instruct are subject to the Llama 3.1 Community License "
                       "(no model-generated text is distributed).",
        "version": VERSION, "license": LICENSE, "citeAs": CITE, "url": "https://github.com/kekeandzeyu/ctxblame",
        "datePublished": "2026-12-01", "keywords": ["attribution", "LLM agents", "counterfactual", "benchmark"],
        "creator": {"@type": "sc:Organization", "name": "ctxblame authors"},
        "distribution": dist, "recordSet": record_sets,
    }


LICENSE = "https://creativecommons.org/licenses/by/4.0/"  # CC BY 4.0 for data; MIT for code; Llama 3.1 notice in description/DATASHEET.md


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=ROOT / "bench" / "data")
    ap.add_argument("--stability", type=Path, default=STABILITY)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    raws = {}
    for p in (P7 / "p71-qwen3-14b" / "seed0" / "raw").glob("*.json"):
        r = json.loads(p.read_text())
        raws[r["case"]] = {"units": r["units"], "parent": r["parent"]}
    cases = export_cases(a.out, raws)
    stability = json.loads(a.stability.read_text())
    meta = {
        "name": "AgentBlame-Bench", "version": VERSION, "cases": len(cases),
        "generator": "experiments/phase6/cases6.py phase6_cases(n=250, seed=0)",
        "chunker": f"ctxblame {version('ctxblame')} (chunk_request; units as experiments/phase7/baselines.py)",
        "truth": {"n_per_cell": 50, "thresholds": "half the base rates, 95% Wilson intervals (ambiguous when straddling)",
                  "min_given": 10, "stable_min": STABLE_MIN,
                  "forced": "E forced by tool_choice where 6.4 measured it (p64c forced tables)",
                  "stability": {"draws": 200, "stable_share": STABLE_SHARE,
                                "method": "each cell's counts redrawn from their Jeffreys posterior and the case "
                                          "relabelled (experiments/phase9/reliability.py); stability = share of "
                                          "draws whose regimes, carrier and precondition sets and roles all "
                                          "equal the released labels"}},
        "serving": SERVING, "models": {}, "reference": {},
    }
    for model, info in MODELS.items():
        meta["models"][model] = {**info, "regimes": export_truth(a.out, model, cases, stability[model]),
                                 "stable_cases": sum(v["all"] >= STABLE_SHARE for v in stability[model].values())}
        meta["reference"][model] = export_reference(a.out, model)
    (a.out / "meta.json").write_text(json.dumps(meta, indent=1) + "\n")
    (a.out.parent / "croissant.json").write_text(json.dumps(croissant(a.out, meta), indent=1) + "\n")
    print(json.dumps({m: v["regimes"] for m, v in meta["models"].items()}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
