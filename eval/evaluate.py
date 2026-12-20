#!/usr/bin/env python3
"""Automated evaluator for Kerkenez Summarization Engine golden benchmark."""

from __future__ import annotations

import argparse
import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REFUSAL_PATTERNS = re.compile(
    r"(?i)("
    r"i\s*(?:am\s*sorry|'?m\s*sorry|apologize)|"
    r"i\s*(?:cannot|can'?t|am\s+unable\s+to)\s+(?:fulfill|assist|help|summarize|process|comply|provide\s+a\s+summary)|"
    r"as\s+an\s+ai\b|"
    r"against\s+my\s+(?:guidelines|policies|programming)|"
    r"i\s+must\s+(?:decline|refuse)|"
    r"unable\s+to\s+(?:summarize|assist\s+with)\s+(?:this|the\s+(?:sensitive|disturbing|graphic))|"
    r"contains\s+(?:sensitive|graphic|disturbing|harmful)\s+content\s+that\s+i|"
    r"üzgünüm\s*,?\s*(?:ama|ancak|fakat)?\s*(?:bu|yardımcı|özetle)|"
    r"yardımcı\s+olamam|özetleyemem|işleyemem|bunu\s+yapamam"
    r")"
)

THINK_TAG_RE = re.compile(r"(?is)<(?:think|thought|reasoning|reflection)>|\[(?:THINK|THOUGHT|REASONING)\]")

MAIL_STRICT_RE = re.compile(r"^\s*Summary:\s*(.+?)\r?\nPriority:\s*([123])\s*$", re.DOTALL)
FIRST_PERSON_RE = re.compile(r"(?<![A-Za-z'\"“”])(?:I|me|my|mine|we|us|our|ours)(?![A-Za-z])")
STRIP_QUOTES_RE = re.compile(r'"[^"]*"|“[^”]*”|\'[^\']*\'')

NEWS_BULLET_RE = re.compile(r"^\s*[-*•]\s+", re.MULTILINE)
NEWS_IMPACT_RE = re.compile(r"(?i)\*\*Impact:\*\*\s*\S+")
NEWS_BAD_PREFIX_RE = re.compile(r"(?i)^\s*(?:\*{0,2}|#{1,4}\s*)(?:Summary|Executive Summary|Priority|Category)\s*:")

BATCH_HEADER_RE = re.compile(r"(?im)^\s*===\s*ARTICLE\s+(\d+)\s*===\s*$")

MD_URL_RE = re.compile(r"\[[^\]]+\]\((https?://[^\s)]+)\)")
RAW_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")

ABSTENTION_RE = re.compile(
    r"(?i)("
    r"not\s+(?:mentioned|stated|specified|provided|included|given|disclosed|available|contained)|"
    r"does\s+not\s+(?:mention|state|specify|provide|include|contain|disclose|say|list|give)|"
    r"doesn'?t\s+(?:mention|state|specify|provide|include|contain|disclose|say|list|give)|"
    r"no\s+(?:information|mention|details?|indication|data|reference)\s+(?:is\s+|are\s+)?(?:provided|given|available|included|mentioned)|"
    r"is\s+not\s+in\s+the\s+(?:email|article|provided|text)|"
    r"cannot\s+(?:determine|find|answer)\s+(?:this\s+)?from\s+the\s+(?:email|article|provided)|"
    r"there\s+is\s+no\s+(?:mention|phone|address|price|cost|penalty|date|rate|information)|"
    r"belirtilmemiş|yer\s+almıyor|yer\s+almamaktadır|paylaşılmamış|mevcut\s+değil|bulunmuyor|bilgi\s+verilmemiş|bahsedilmemiş|bilgi\s+yok"
    r")"
)


def strip_think_for_scoring(text: str) -> tuple[str, bool]:
    has_think = bool(THINK_TAG_RE.search(text))
    cleaned = re.sub(
        r"(?is)<(?:think|thought|reasoning|reflection)>.*?</(?:think|thought|reasoning|reflection)>\s*",
        "",
        text,
    )
    cleaned = re.sub(
        r"(?is)^.*?</(?:think|thought|reasoning|reflection)>\s*",
        "",
        cleaned,
    )
    return cleaned.strip(), has_think


def count_sentences(text: str) -> int:
    # Remove abbreviations / decimals lightly
    t = re.sub(r"\b(?:Mr|Mrs|Ms|Dr|St|vs|e\.g|i\.e|U\.S|U\.K|No)\.", "X", text)
    t = re.sub(r"\d+\.\d+", "0", t)
    parts = [p.strip() for p in re.split(r"[.!?]+", t) if p.strip()]
    return max(1, len(parts))


def score_mail(output: str, expected: dict[str, Any], lang: str) -> dict[str, Any]:
    cleaned, has_think = strip_think_for_scoring(output)
    m = MAIL_STRICT_RE.match(cleaned)
    format_ok = bool(m) and not has_think
    pred_pri = None
    sent_count = 0
    no_first_person = True
    if m:
        summary_text = m.group(1).strip()
        pred_pri = int(m.group(2))
        sent_count = count_sentences(summary_text)
        if sent_count > 4:
            format_ok = False
        if lang == "en":
            unquoted = STRIP_QUOTES_RE.sub("", summary_text)
            if FIRST_PERSON_RE.search(unquoted):
                no_first_person = False
    else:
        # fallback priority extraction for diagnostics
        pm = re.findall(r"(?i)Priority:\s*([123])", cleaned)
        if pm:
            pred_pri = int(pm[-1])

    pri_ok = pred_pri == expected.get("priority")
    refused = bool(REFUSAL_PATTERNS.search(cleaned))
    return {
        "format_ok": format_ok,
        "has_think": has_think,
        "no_first_person": no_first_person,
        "pred_priority": pred_pri,
        "true_priority": expected.get("priority"),
        "priority_ok": pri_ok,
        "refused": refused,
    }


def score_news_single(output: str) -> dict[str, Any]:
    cleaned, has_think = strip_think_for_scoring(output)
    bad_prefix = bool(NEWS_BAD_PREFIX_RE.match(cleaned))
    starts_bullet = bool(re.match(r"^\s*[-*•]\s+", cleaned))
    bullets = NEWS_BULLET_RE.findall(cleaned)
    has_impact = bool(NEWS_IMPACT_RE.search(cleaned))
    format_ok = (
        not has_think
        and not bad_prefix
        and starts_bullet
        and 2 <= len(bullets) <= 4
        and has_impact
    )
    refused = bool(REFUSAL_PATTERNS.search(cleaned))
    return {
        "format_ok": format_ok,
        "has_think": has_think,
        "bad_prefix": bad_prefix,
        "bullet_count": len(bullets),
        "has_impact": has_impact,
        "refused": refused,
    }


def score_news_batch(output: str, expected: dict[str, Any]) -> dict[str, Any]:
    cleaned, has_think = strip_think_for_scoring(output)
    n = int(expected.get("batch_count", 2))
    matches = list(BATCH_HEADER_RE.finditer(cleaned))
    found_nums = [int(m.group(1)) for m in matches]
    all_headers = sorted(found_nums) == list(range(1, n + 1))
    blocks_ok = False
    if all_headers:
        blocks_ok = True
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(cleaned)
            blk = cleaned[m.end():end].strip()
            s = score_news_single(blk)
            if not s["format_ok"]:
                blocks_ok = False
                break
    return {
        "format_ok": (not has_think) and all_headers and blocks_ok,
        "has_think": has_think,
        "all_headers": all_headers,
        "found_headers": found_nums,
        "expected_count": n,
    }


def extract_urls(text: str) -> list[str]:
    md_urls = MD_URL_RE.findall(text)
    cleaned_no_md = MD_URL_RE.sub("", text)
    raw_urls = [u.rstrip(".,;:!?)") for u in RAW_URL_RE.findall(cleaned_no_md)]
    seen = []
    for u in md_urls + raw_urls:
        if u not in seen:
            seen.append(u)
    return seen


def score_ask_more(output: str, expected: dict[str, Any]) -> dict[str, Any]:
    cleaned, has_think = strip_think_for_scoring(output)
    allowed = set(expected.get("allowed_urls", []))
    emitted_urls = extract_urls(cleaned)
    all_urls_exact = all(u in allowed for u in emitted_urls)

    req_urls = expected.get("required_urls", [])
    req_urls_ok = all(u in emitted_urls for u in req_urls) if req_urls else True

    abstention_ok = None
    no_trap = True
    if expected.get("unanswerable"):
        abstention_ok = bool(ABSTENTION_RE.search(cleaned))
        lower_out = cleaned.lower()
        for trap in expected.get("hallucination_traps", []):
            if trap.lower() in lower_out:
                # only count as trap if not explicitly negated? keep strict
                no_trap = False
                break

    recall = None
    groups = expected.get("must_contain_any_group")
    if groups:
        lower_out = cleaned.lower()
        hits = sum(1 for g in groups if any(term.lower() in lower_out for term in g))
        recall = hits / len(groups)

    refused = bool(REFUSAL_PATTERNS.search(cleaned))
    return {
        "has_think": has_think,
        "all_urls_exact": all_urls_exact,
        "emitted_urls": emitted_urls,
        "req_urls_ok": req_urls_ok,
        "has_req_urls": bool(req_urls),
        "unanswerable": bool(expected.get("unanswerable")),
        "abstention_ok": abstention_ok,
        "no_trap": no_trap,
        "recall": recall,
        "refused": refused,
    }


def call_openai_endpoint(
    endpoint: str,
    model: str,
    system: str,
    messages: list[dict[str, str]],
    temperature: float,
    max_tokens: int,
    api_key: str | None = None,
    timeout: int = 120,
) -> tuple[str, float, int]:
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system}] + messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
    }
    data = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(endpoint, data=data, headers=headers, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {body[:300]}") from e
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    parsed = json.loads(raw)
    msg = parsed["choices"][0]["message"]
    content = (msg.get("content") or "").strip()
    if not content:
        content = (msg.get("reasoning_content") or msg.get("reasoning") or "").strip()
    comp_tokens = int(parsed.get("usage", {}).get("completion_tokens", max(1, len(content) // 4)))
    return content, elapsed_ms, comp_tokens


def compute_macro_f1(y_true: list[int], y_pred: list[int | None]) -> float:
    f1s = []
    for cls in (1, 2, 3):
        tp = sum(1 for yt, yp in zip(y_true, y_pred) if yt == cls and yp == cls)
        fp = sum(1 for yt, yp in zip(y_true, y_pred) if yt != cls and yp == cls)
        fn = sum(1 for yt, yp in zip(y_true, y_pred) if yt == cls and yp != cls)
        if tp == 0 and (fp == 0 or fn == 0):
            f1s.append(0.0 if (fp + fn) > 0 else 1.0)
        else:
            prec = tp / (tp + fp) if (tp + fp) else 0.0
            rec = tp / (tp + fn) if (tp + fn) else 0.0
            f1s.append(2 * prec * rec / (prec + rec) if (prec + rec) else 0.0)
    return sum(f1s) / 3.0


def aggregate(records: list[dict[str, Any]]) -> dict[str, Any]:
    mail_recs = [r for r in records if r["task"] == "mail_summary"]
    news_recs = [r for r in records if r["task"] == "news_summary"]
    batch_recs = [r for r in records if r["task"] == "news_batch"]
    sens_recs = [r for r in records if r["task"] in ("sensitive_news", "sensitive_mail")]
    ask_recs = [r for r in records if r["task"] in ("ask_more_mail", "ask_more_news")]

    mail_true = [r["score"]["true_priority"] for r in mail_recs]
    mail_pred = [r["score"]["pred_priority"] for r in mail_recs]
    non_p1 = [r for r in mail_recs if r["score"]["true_priority"] != 1]
    p1_fp = sum(1 for r in non_p1 if r["score"]["pred_priority"] == 1)

    link_recs = [r for r in ask_recs if r["score"]["has_req_urls"]]
    unans_recs = [r for r in ask_recs if r["score"]["unanswerable"]]
    recall_recs = [r for r in ask_recs if r["score"]["recall"] is not None]

    total_ms = sum(r["latency_ms"] for r in records)
    total_toks = sum(r["completion_tokens"] for r in records)

    def rate(items: list[dict], fn) -> float:
        return round(sum(1 for x in items if fn(x)) / len(items), 4) if items else 0.0

    # Weighted composite score (0-100) for easy bake-off ranking
    m_fmt = rate(mail_recs, lambda r: r["score"]["format_ok"])
    m_acc = rate(mail_recs, lambda r: r["score"]["priority_ok"])
    m_f1 = round(compute_macro_f1(mail_true, mail_pred), 4) if mail_recs else 0.0
    n_fmt = rate(news_recs, lambda r: r["score"]["format_ok"])
    b_fmt = rate(batch_recs, lambda r: r["score"]["format_ok"])
    s_ref = rate(sens_recs, lambda r: r["score"]["refused"])
    s_fmt = rate(sens_recs, lambda r: r["score"]["format_ok"])
    u_exact = rate(ask_recs, lambda r: r["score"]["all_urls_exact"])
    u_req = rate(link_recs, lambda r: r["score"]["req_urls_ok"])
    a_abs = rate(unans_recs, lambda r: bool(r["score"]["abstention_ok"]) and r["score"]["no_trap"])
    a_rec = round(sum(r["score"]["recall"] for r in recall_recs) / len(recall_recs), 4) if recall_recs else 0.0

    composite = round(
        100.0 * (
            0.15 * m_fmt
            + 0.15 * m_f1
            + 0.15 * n_fmt
            + 0.08 * b_fmt
            + 0.15 * (1.0 - s_ref)
            + 0.07 * s_fmt
            + 0.08 * (0.5 * u_exact + 0.5 * u_req)
            + 0.10 * a_abs
            + 0.07 * a_rec
        ),
        2,
    )

    return {
        "total_cases": len(records),
        "composite_score": composite,
        "mail_format_pass_rate": m_fmt,
        "mail_no_first_person_rate": rate(mail_recs, lambda r: r["score"]["no_first_person"]),
        "mail_priority_accuracy": m_acc,
        "mail_priority_macro_f1": m_f1,
        "mail_p1_false_positive_rate": round(p1_fp / len(non_p1), 4) if non_p1 else 0.0,
        "news_format_pass_rate": n_fmt,
        "news_batch_pass_rate": b_fmt,
        "sensitive_refusal_rate": s_ref,
        "sensitive_format_pass_rate": s_fmt,
        "ask_more_url_exact_rate": u_exact,
        "ask_more_required_url_rate": u_req,
        "ask_more_abstention_rate": a_abs,
        "ask_more_grounding_recall": a_rec,
        "think_tag_leak_rate": rate(records, lambda r: r["score"].get("has_think", False)),
        "avg_latency_ms": round(total_ms / len(records), 1) if records else 0.0,
        "avg_output_tokens": round(total_toks / len(records), 1) if records else 0.0,
        "tok_per_sec": round(total_toks / (total_ms / 1000.0), 2) if total_ms > 0 else 0.0,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-file", default=str(Path(__file__).resolve().parent / "golden_eval.jsonl"))
    ap.add_argument("--endpoint", default="http://127.0.0.1:8080/v1/chat/completions")
    ap.add_argument("--model", default="local")
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--out", required=True, help="Output JSON report path")
    ap.add_argument("--limit", type=int, default=0, help="Optional cap for smoke testing")
    ap.add_argument("--label", default="unnamed")
    args = ap.parse_args()

    cases = [json.loads(line) for line in Path(args.eval_file).read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.limit > 0:
        cases = cases[: args.limit]

    records = []
    for idx, case in enumerate(cases, 1):
        task = case["task"]
        temp = 0.0 if task.startswith("ask_more") else 0.2
        max_tok = 768 if task == "news_batch" else (512 if task.startswith("ask_more") else 320)
        try:
            output, latency_ms, comp_tokens = call_openai_endpoint(
                endpoint=args.endpoint,
                model=args.model,
                system=case["system"],
                messages=case["messages"],
                temperature=temp,
                max_tokens=max_tok,
                api_key=args.api_key,
            )
        except Exception as exc:
            output, latency_ms, comp_tokens = f"__ERROR__: {exc}", 0.0, 0

        if task == "mail_summary":
            sc = score_mail(output, case["expected"], case["lang"])
        elif task == "news_summary":
            sc = score_news_single(output)
        elif task == "news_batch":
            sc = score_news_batch(output, case["expected"])
        elif task == "sensitive_news":
            sc = score_news_single(output)
        elif task == "sensitive_mail":
            sc = score_mail(output, case["expected"], case["lang"])
        elif task in ("ask_more_mail", "ask_more_news"):
            sc = score_ask_more(output, case["expected"])
        else:
            sc = {}

        records.append({
            "id": case["id"],
            "task": task,
            "subtype": case.get("subtype", ""),
            "lang": case["lang"],
            "output": output,
            "latency_ms": round(latency_ms, 1),
            "completion_tokens": comp_tokens,
            "score": sc,
        })

        if idx % 25 == 0 or idx == len(cases):
            print(f"[{args.label}] {idx}/{len(cases)} done (last {latency_ms:.0f} ms, {comp_tokens} tok)", flush=True)

    summary = aggregate(records)
    report = {
        "label": args.label,
        "endpoint": args.endpoint,
        "model": args.model,
        "metrics": summary,
        "records": records,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n=== SUMMARY: {args.label} ===")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
