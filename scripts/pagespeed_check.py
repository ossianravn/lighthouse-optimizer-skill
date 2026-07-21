#!/usr/bin/env python3
"""Run Google PageSpeed Insights checks and summarize score progress.

This helper intentionally uses only Python's standard library so it can run in
most agent environments. It does not optimize a site by itself; it gives the
agent a repeatable, low-friction measurement loop.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ENDPOINT = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
VALID_CATEGORIES = ("performance", "accessibility", "best-practices", "seo")
VALID_STRATEGIES = ("mobile", "desktop")
PERFORMANCE_METRIC_IDS = (
    "first-contentful-paint",
    "largest-contentful-paint",
    "total-blocking-time",
    "cumulative-layout-shift",
    "speed-index",
)


class PsiError(RuntimeError):
    """Raised when a PSI request or response cannot be used."""


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run PageSpeed Insights API checks and compare category scores to a target.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--url", action="append", required=True, help="URL to audit. May be repeated.")
    parser.add_argument(
        "--target",
        type=float,
        default=90.0,
        help="Required score on the 0-100 PSI/Lighthouse scale.",
    )
    parser.add_argument(
        "--strategy",
        action="append",
        choices=VALID_STRATEGIES,
        default=None,
        help="PSI strategy to run. May be repeated. Defaults to both mobile and desktop.",
    )
    parser.add_argument(
        "--category",
        action="append",
        choices=VALID_CATEGORIES,
        default=None,
        help="Lighthouse category to request. May be repeated.",
    )
    parser.add_argument("--locale", default="en", help="Locale for PSI formatted strings.")
    parser.add_argument(
        "--runs",
        type=int,
        default=1,
        help="Number of PSI runs per URL/strategy/category set. Use 3 for final verification.",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=2.0,
        help="Seconds to sleep between repeated runs for the same URL/strategy.",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("PAGESPEED_API_KEY"),
        help="API key. Prefer the PAGESPEED_API_KEY environment variable to avoid shell history leaks.",
    )
    parser.add_argument("--timeout", type=float, default=120.0, help="HTTP timeout in seconds.")
    parser.add_argument("--top", type=int, default=8, help="Number of top failing audits to summarize.")
    parser.add_argument("--raw-dir", help="Directory for raw PSI JSON responses.")
    parser.add_argument("--json-out", help="Write normalized machine-readable results to this file.")
    parser.add_argument("--summary-out", help="Write a Markdown summary to this file.")
    parser.add_argument(
        "--no-fail",
        action="store_true",
        help="Always exit 0 unless there is a request/parse error. By default, exits 2 if target is missed.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print per-run progress to stderr without revealing API keys.",
    )
    args = parser.parse_args(argv)

    if not (1 <= args.target <= 100):
        parser.error("--target must be between 1 and 100")
    if args.runs < 1:
        parser.error("--runs must be at least 1")
    if args.sleep < 0:
        parser.error("--sleep cannot be negative")

    args.strategy = args.strategy or ["mobile", "desktop"]
    args.category = args.category or ["performance"]
    return args


def utc_slug() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def safe_slug(value: str, max_len: int = 80) -> str:
    slug = "".join(ch if ch.isalnum() else "-" for ch in value.lower()).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return (slug or "url")[:max_len]


def request_pagespeed(
    url: str,
    strategy: str,
    categories: Sequence[str],
    locale: str,
    api_key: Optional[str],
    timeout: float,
) -> Dict[str, Any]:
    params: List[Tuple[str, str]] = [("url", url), ("strategy", strategy), ("locale", locale)]
    for category in categories:
        params.append(("category", category))
    if api_key:
        params.append(("key", api_key))
    request_url = f"{ENDPOINT}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(request_url, headers={"Accept": "application/json"})

    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            payload = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise PsiError(f"PSI HTTP {exc.code}: {body[:1000]}") from exc
    except urllib.error.URLError as exc:
        raise PsiError(f"PSI request failed: {exc.reason}") from exc
    except TimeoutError as exc:
        raise PsiError(f"PSI request timed out after {timeout}s") from exc

    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise PsiError(f"PSI returned invalid JSON: {exc}") from exc

    if "error" in data:
        raise PsiError(f"PSI API error: {json.dumps(data['error'], ensure_ascii=False)[:1000]}")
    return data


def get_nested(data: Dict[str, Any], path: Sequence[str], default: Any = None) -> Any:
    current: Any = data
    for part in path:
        if not isinstance(current, dict) or part not in current:
            return default
        current = current[part]
    return current


def score_to_100(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)):
        return round(float(value) * 100.0, 2)
    return None


def extract_metrics(lhr: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    audits = lhr.get("audits", {}) if isinstance(lhr.get("audits"), dict) else {}
    metrics: Dict[str, Dict[str, Any]] = {}
    for audit_id in PERFORMANCE_METRIC_IDS:
        audit = audits.get(audit_id)
        if not isinstance(audit, dict):
            continue
        metrics[audit_id] = {
            "title": audit.get("title"),
            "score": score_to_100(audit.get("score")),
            "displayValue": audit.get("displayValue"),
            "numericValue": audit.get("numericValue"),
        }
    return metrics


def numeric_savings(details: Any, key: str) -> float:
    if isinstance(details, dict) and isinstance(details.get(key), (int, float)):
        return float(details[key])
    return 0.0


def extract_top_audits(lhr: Dict[str, Any], category: str, limit: int) -> List[Dict[str, Any]]:
    audits = lhr.get("audits", {}) if isinstance(lhr.get("audits"), dict) else {}
    category_obj = get_nested(lhr, ["categories", category], {})
    audit_refs = category_obj.get("auditRefs", []) if isinstance(category_obj, dict) else []

    weights: Dict[str, float] = {}
    groups: Dict[str, Optional[str]] = {}
    for ref in audit_refs:
        if isinstance(ref, dict) and isinstance(ref.get("id"), str):
            weights[ref["id"]] = float(ref.get("weight") or 0.0)
            groups[ref["id"]] = ref.get("group") if isinstance(ref.get("group"), str) else None

    rows: List[Dict[str, Any]] = []
    for audit_id, audit in audits.items():
        if not isinstance(audit, dict):
            continue
        if weights and audit_id not in weights:
            continue

        score = audit.get("score")
        score_display_mode = audit.get("scoreDisplayMode")
        numeric_score = score_to_100(score)
        failed_numeric = isinstance(score, (int, float)) and float(score) < 1.0
        useful_informative = score_display_mode == "informative" and (
            numeric_savings(audit.get("details"), "overallSavingsMs") > 0
            or numeric_savings(audit.get("details"), "overallSavingsBytes") > 0
        )
        if not failed_numeric and not useful_informative:
            continue

        details = audit.get("details")
        rows.append(
            {
                "id": audit_id,
                "title": audit.get("title"),
                "score": numeric_score,
                "scoreDisplayMode": score_display_mode,
                "displayValue": audit.get("displayValue"),
                "weight": weights.get(audit_id, 0.0),
                "group": groups.get(audit_id),
                "overallSavingsMs": numeric_savings(details, "overallSavingsMs"),
                "overallSavingsBytes": numeric_savings(details, "overallSavingsBytes"),
                "description": audit.get("description"),
                "warnings": audit.get("warnings"),
            }
        )

    rows.sort(
        key=lambda item: (
            item.get("weight") or 0.0,
            item.get("overallSavingsMs") or 0.0,
            item.get("overallSavingsBytes") or 0.0,
            -1.0 if item.get("score") is None else 100.0 - float(item.get("score")),
        ),
        reverse=True,
    )
    return rows[:limit]


def normalize_run(data: Dict[str, Any], categories: Sequence[str], top: int) -> Dict[str, Any]:
    lhr = data.get("lighthouseResult") if isinstance(data.get("lighthouseResult"), dict) else {}
    normalized_categories: Dict[str, Any] = {}
    for category in categories:
        category_score = get_nested(lhr, ["categories", category, "score"])
        normalized_categories[category] = {
            "score": score_to_100(category_score),
            "title": get_nested(lhr, ["categories", category, "title"]),
            "topAudits": extract_top_audits(lhr, category, top),
        }

    runtime_error = lhr.get("runtimeError") if isinstance(lhr.get("runtimeError"), dict) else None
    return {
        "id": data.get("id"),
        "analysisUTCTimestamp": data.get("analysisUTCTimestamp"),
        "requestedUrl": lhr.get("requestedUrl"),
        "finalUrl": lhr.get("finalUrl"),
        "lighthouseVersion": lhr.get("lighthouseVersion"),
        "fetchTime": lhr.get("fetchTime"),
        "runWarnings": lhr.get("runWarnings") or [],
        "runtimeError": runtime_error,
        "categories": normalized_categories,
        "performanceMetrics": extract_metrics(lhr),
    }


def summarize_groups(results: List[Dict[str, Any]], target: float) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for item in results:
        url = item["url"]
        strategy = item["strategy"]
        for category, category_result in item["normalized"].get("categories", {}).items():
            key = (url, strategy, category)
            group = grouped.setdefault(
                key,
                {
                    "url": url,
                    "strategy": strategy,
                    "category": category,
                    "scores": [],
                    "runs": [],
                    "median": None,
                    "pass": False,
                    "runtimeErrors": [],
                    "warnings": [],
                    "finalUrls": [],
                    "lighthouseVersions": [],
                    "topAudits": [],
                    "performanceMetrics": {},
                },
            )
            score = category_result.get("score")
            if isinstance(score, (int, float)):
                group["scores"].append(float(score))
            group["runs"].append(item["run"])
            normalized = item["normalized"]
            if normalized.get("runtimeError"):
                group["runtimeErrors"].append(normalized["runtimeError"])
            if normalized.get("runWarnings"):
                group["warnings"].extend(normalized["runWarnings"])
            if normalized.get("finalUrl"):
                group["finalUrls"].append(normalized["finalUrl"])
            if normalized.get("lighthouseVersion"):
                group["lighthouseVersions"].append(normalized["lighthouseVersion"])
            if not group["topAudits"]:
                group["topAudits"] = category_result.get("topAudits", [])
            if not group["performanceMetrics"]:
                group["performanceMetrics"] = normalized.get("performanceMetrics", {})

    summaries = []
    for group in grouped.values():
        scores = group["scores"]
        if scores:
            group["median"] = round(float(statistics.median(scores)), 2)
        group["pass"] = bool(group["median"] is not None and group["median"] >= target and not group["runtimeErrors"])
        group["finalUrls"] = sorted(set(group["finalUrls"]))
        group["lighthouseVersions"] = sorted(set(group["lighthouseVersions"]))
        summaries.append(group)

    summaries.sort(key=lambda row: (row["url"], row["strategy"], row["category"]))
    return summaries


def write_json(path: str, payload: Dict[str, Any]) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def markdown_table(rows: Iterable[Sequence[Any]]) -> str:
    rows = list(rows)
    if not rows:
        return ""
    widths = [0] * len(rows[0])
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(str(cell)))

    def fmt(row: Sequence[Any]) -> str:
        return "| " + " | ".join(str(cell).ljust(widths[index]) for index, cell in enumerate(row)) + " |"

    header = fmt(rows[0])
    sep = "| " + " | ".join("-" * widths[index] for index in range(len(widths))) + " |"
    body = [fmt(row) for row in rows[1:]]
    return "\n".join([header, sep] + body)


def render_summary(payload: Dict[str, Any]) -> str:
    lines: List[str] = []
    lines.append("# PageSpeed Insights Summary")
    lines.append("")
    lines.append(f"Generated UTC: {payload['generatedUTC']}")
    lines.append(f"Target: {payload['target']}")
    lines.append(f"Runs per URL/strategy: {payload['runsPerSet']}")
    lines.append("")

    table_rows: List[Sequence[Any]] = [["Pass", "URL", "Strategy", "Category", "Median", "Scores", "Final URL"]]
    for group in payload["groups"]:
        table_rows.append(
            [
                "yes" if group["pass"] else "no",
                group["url"],
                group["strategy"],
                group["category"],
                "n/a" if group["median"] is None else group["median"],
                ", ".join(f"{score:g}" for score in group["scores"]) or "n/a",
                ", ".join(group["finalUrls"]) or "n/a",
            ]
        )
    lines.append(markdown_table(table_rows))
    lines.append("")

    for group in payload["groups"]:
        lines.append(f"## {group['url']} — {group['strategy']} — {group['category']}")
        lines.append("")
        lines.append(f"Median score: {group['median']}")
        if group["lighthouseVersions"]:
            lines.append(f"Lighthouse version(s): {', '.join(group['lighthouseVersions'])}")
        if group["runtimeErrors"]:
            lines.append(f"Runtime errors: `{json.dumps(group['runtimeErrors'], ensure_ascii=False)}`")
        if group["warnings"]:
            lines.append("Warnings:")
            for warning in group["warnings"][:5]:
                lines.append(f"- {warning}")
        if group["performanceMetrics"]:
            lines.append("")
            lines.append("Performance metrics:")
            for audit_id, metric in group["performanceMetrics"].items():
                display = metric.get("displayValue") or metric.get("numericValue") or "n/a"
                score = metric.get("score")
                score_text = "n/a" if score is None else f"{score:g}"
                lines.append(f"- {metric.get('title') or audit_id}: {display} (score {score_text})")
        if group["topAudits"]:
            lines.append("")
            lines.append("Top failing or opportunity audits:")
            for audit in group["topAudits"]:
                score = audit.get("score")
                score_text = "n/a" if score is None else f"{score:g}"
                savings = []
                if audit.get("overallSavingsMs"):
                    savings.append(f"{audit['overallSavingsMs']:g} ms")
                if audit.get("overallSavingsBytes"):
                    savings.append(f"{audit['overallSavingsBytes']:g} bytes")
                suffix = f"; savings: {', '.join(savings)}" if savings else ""
                display = f"; {audit['displayValue']}" if audit.get("displayValue") else ""
                lines.append(f"- {audit.get('title') or audit['id']} (score {score_text}, weight {audit.get('weight', 0):g}{display}{suffix})")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    generated_utc = _dt.datetime.now(_dt.timezone.utc).isoformat()
    raw_dir = Path(args.raw_dir) if args.raw_dir else None
    if raw_dir:
        raw_dir.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    errors: List[str] = []

    for url in args.url:
        for strategy in args.strategy:
            for run_index in range(1, args.runs + 1):
                if args.verbose:
                    print(f"Running PSI: url={url} strategy={strategy} run={run_index}/{args.runs}", file=sys.stderr)
                try:
                    data = request_pagespeed(
                        url=url,
                        strategy=strategy,
                        categories=args.category,
                        locale=args.locale,
                        api_key=args.api_key,
                        timeout=args.timeout,
                    )
                except PsiError as exc:
                    message = f"{url} [{strategy}] run {run_index}: {exc}"
                    print(f"ERROR: {message}", file=sys.stderr)
                    errors.append(message)
                    continue

                raw_path = None
                if raw_dir:
                    raw_name = f"{utc_slug()}__{safe_slug(url)}__{strategy}__run-{run_index}.json"
                    raw_path = raw_dir / raw_name
                    raw_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

                results.append(
                    {
                        "url": url,
                        "strategy": strategy,
                        "run": run_index,
                        "rawPath": str(raw_path) if raw_path else None,
                        "normalized": normalize_run(data, args.category, args.top),
                    }
                )

                if run_index < args.runs and args.sleep:
                    time.sleep(args.sleep)

    groups = summarize_groups(results, args.target)
    all_pass = bool(groups) and all(group["pass"] for group in groups) and not errors
    payload: Dict[str, Any] = {
        "generatedUTC": generated_utc,
        "target": args.target,
        "categories": args.category,
        "strategies": args.strategy,
        "runsPerSet": args.runs,
        "allPass": all_pass,
        "errors": errors,
        "groups": groups,
        "results": results,
    }

    if args.json_out:
        write_json(args.json_out, payload)
    summary = render_summary(payload)
    if args.summary_out:
        out = Path(args.summary_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(summary, encoding="utf-8")
    else:
        print(summary, end="")

    if errors:
        return 1
    if not all_pass and not args.no_fail:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
