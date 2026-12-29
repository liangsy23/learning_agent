"""Run python -m learning.usage_summary gateway.jsonl app.jsonl [cases.jsonl].

Optional local synthetic cases use kind=answer_check plus model, operation,
layer, case (cross_course or source_revision), answer, required and forbidden.
The last two fields are lists of distinct markers in a controlled question.
Only aggregate results are printed. Never put raw answers in ALAN_USAGE_FILE.
"""
from collections import defaultdict
import json
import math
from pathlib import Path
from statistics import median
import sys


def fact_check(*, model, operation, case, answer, required, forbidden, layer="gateway"):
    """Score exact markers, rejecting contamination even when the correct fact is present."""
    if (case not in ("cross_course","source_revision") or not isinstance(answer,str)
            or not all(isinstance(values,list) and values and all(isinstance(v,str) and v.strip() for v in values)
                       for values in (required,forbidden)) or set(required).intersection(forbidden)):
        raise ValueError("Invalid answer check")
    recovered = all(v in answer for v in required) and not any(v in answer for v in forbidden)
    return dict(kind="fact_check", layer=layer, model=model, operation=operation, case=case, recovered=recovered)


def summarize(records):
    groups=defaultdict(list)
    for row in records:
        if row.get("kind")=="answer_check":
            row=fact_check(**{key:row[key] for key in (
                "layer","model","operation","case","answer","required","forbidden")})
        groups[(row.get("layer","legacy"),row["model"],row["operation"])].append(row)
    results=[]
    for (layer,model,operation),group in sorted(groups.items()):
        # Gateway and app rows may describe the same physical call. Keep
        # layers separate and never count evaluation labels as requests.
        rows=[row for row in group if row.get("kind")!="fact_check"]
        total=len(rows)
        measured=[row for row in rows if type(row.get("input")) is int and row["input"]>=0]
        with_cache=[row for row in measured if type(row.get("cached")) is int and 0<=row["cached"]<=row["input"]]
        base=sum(row["input"] for row in with_cache)
        first=[row["first"] for row in rows if type(row.get("first")) in (float,int)
               and math.isfinite(row["first"]) and row["first"]>=0]
        status=[row["success"] for row in rows if isinstance(row.get("success"),bool)]
        recovered=[row["recovered"] for row in group if isinstance(row.get("recovered"),bool)]
        cases={}
        for case in ("cross_course","source_revision"):
            checks=[row["recovered"] for row in group if row.get("case")==case and isinstance(row.get("recovered"),bool)]
            if checks:
                cases[case]=dict(samples=len(checks),recall=sum(checks)/len(checks))
        results.append(dict(layer=layer,model=model,operation=operation,requests=total,
            usage_coverage=len(measured)/total if total else None,
            cache_coverage=len(with_cache)/total if total else None,
            cached_fraction=sum(row["cached"] for row in with_cache)/base if base else None,
            first_samples=len(first),median_first_seconds=median(first) if first else None,
            status_samples=len(status),status_coverage=len(status)/total if total else None,
            failure_fraction=status.count(False)/len(status) if status else None,
            cases=cases,
            tested_facts=len(recovered),fact_recall=sum(recovered)/len(recovered) if recovered else None))
    return results


if __name__=="__main__":
    def records():
        for filename in sys.argv[1:]:
            with Path(filename).open(encoding="utf-8") as source:
                for line in source:
                    if line.strip():
                        yield json.loads(line)
    print(json.dumps(summarize(records()),indent=2,ensure_ascii=False))
