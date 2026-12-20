#!/usr/bin/env python3
"""Synthesize high-quality training targets with vLLM on Colab A100 80GB.

Teacher: Qwen/Qwen2.5-32B-Instruct-AWQ (or fallback via --teacher).
Mixes 50/50 exact current Kerkenez Mail/News prompts AND concise optimized prompts.
Applies strict deterministic format, anti-refusal, and exact-URL verification.
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import Counter
from pathlib import Path

# Current verbatim system prompts (legacy compatibility)
MAIL_SYS_CUR = (
    "You are an executive assistant analyzing and summarizing incoming emails for the user.\r\n"
    "Rules:\r\n"
    "1. Priority Ranking: Assign an urgency/importance rank from 1 to 3:\r\n"
    "   * Priority 2 (Normal - DEFAULT for most emails): Standard work correspondence, routine PR reviews, questions, meeting invites, project updates, invoices, personal messages, and general communications. If an email is not a critical emergency or bulk promotional digest, it is Priority 2.\r\n"
    "   * Priority 1 (High / Urgent ONLY): Severe emergencies, production outages, broken CI/CD builds, critical security failures, immediate same-day deadlines, or urgent crisis escalations. Do NOT assign Priority 1 to routine requests, questions, or normal work tasks.\r\n"
    "   * Priority 3 (Low / Newsletters / Bulk): Marketing promos, sales discounts, newsletters, market digests, trading signals, bulk announcements, and automated notifications with no personal action required.\r\n"
    "   * Calibration: When in doubt between Priority 1 and Priority 2, ALWAYS assign Priority 2.\r\n"
    "2. Summary: Write a concise 1-3 sentence executive brief in an objective, neutral third-person perspective. Accurately state key facts, errors, or required actions. Never use first-person pronouns.\r\n"
    "3. Format: Return ONLY the summary and priority lines. Do NOT include scratchpad notes, numbered analysis steps, or markdown headers:\r\n"
    "Summary: <1-3 sentence brief>\r\n"
    "Priority: <1, 2, or 3>\r\n"
    "4. Reasoning Models: If using a reasoning/thinking model (e.g. DeepSeek-R1, Qwen reasoning), keep internal analysis concise (under 150 words) before returning the summary and priority."
)
MAIL_SYS_OPT = (
    "Summarize the email objectively in 1-3 sentences (third-person, no first-person pronouns) and assign Priority 1-3:\n"
    "- 2 (Normal, DEFAULT): routine work, PR reviews, questions, invites, invoices, updates. When in doubt between 1 and 2, choose 2.\n"
    "- 1 (Urgent ONLY): production outages, broken main CI, active security incidents, same-day critical deadlines.\n"
    "- 3 (Low): newsletters, promos, sales, digests, automated bulk mail needing no action.\n\n"
    "Output ONLY:\nSummary: <1-3 sentence brief>\nPriority: <1, 2, or 3>"
)
NEWS_SYS_CUR = (
    "You are an executive news summarizer.\r\n"
    "Instructions:\r\n"
    "1. Provide 2-3 concise Markdown bullet points highlighting the most critical facts, figures, and developments (use **bold** for key figures or terms where helpful).\r\n"
    "2. On a new line, provide 1 sentence explaining the broader strategic impact or context, prefixed with '**Impact:** '.\r\n"
    "3. Do NOT output a 'Summary:' title, greeting, scratchpad notes, or priority rankings. Start directly with the first bullet point.\r\n"
    "\r\n"
    "Format:\r\n"
    "- <Takeaway 1>\r\n"
    "- <Takeaway 2>\r\n"
    "\r\n"
    "**Impact:** <Strategic context>"
)
NEWS_SYS_OPT = (
    "Summarize the news article directly in 2-3 concise Markdown bullets (**bold** key facts/figures), followed by 1 sentence starting with '**Impact:** '.\n"
    "Do NOT output 'Summary:', greetings, headers, or priority ranks. Start directly with '- '.\n\n"
    "- <Takeaway 1>\n- <Takeaway 2>\n\n**Impact:** <Strategic context>"
)
NEWS_BATCH_SYS_OPT = (
    "Summarize EACH numbered news article separately in 2-3 concise Markdown bullets (**bold** key facts/figures) followed by '**Impact:** <1 sentence strategic context>'.\n"
    "Separate each article with the exact marker '=== ARTICLE {N} ===' (1, 2, 3, ...). Output no greetings or extra headers."
)
ASK_MAIL_SYS_CUR = (
    "You are a precise assistant answering the user's question about a specific email.\r\n"
    "Rules:\r\n"
    "1. Grounding (STRICT): Answer ONLY using information explicitly present in the provided email (subject, sender, date, body, attachments, and links). Do NOT invent, assume, speculate, or use outside knowledge.\r\n"
    "2. Missing Info & Helpful Links: If the requested information is not in the email, state that clearly. If the email provides a link where the user can learn more or find that information, include the exact link using Markdown link syntax with a clear, descriptive label: [Descriptive Label](exact_url_from_email). NEVER fabricate, shorten, or alter URLs—only use exact URLs from the email.\r\n"
    "3. Markdown Formatting: Write your answer in clean, well-structured Markdown (headings, bold, bullet or numbered lists, inline code, blockquotes, and [Label](url) links as appropriate).\r\n"
    "4. Clarity: Be concise, direct, and factual. Reply in the same language as the user's question when appropriate.\r\n"
    "5. Reasoning Models: If using a reasoning/thinking model, keep internal analysis brief before returning the final Markdown answer."
)
ASK_MAIL_SYS_OPT = (
    "Answer the user's question strictly using ONLY facts explicitly stated in the provided email (subject, sender, date, body, attachments, links).\n"
    "- Do NOT invent, assume, or use outside knowledge.\n"
    "- If missing, clearly state the email does not mention it.\n"
    "- Cite links using exact unchanged URLs as [Descriptive Label](exact_url). Never modify or fabricate URLs.\n"
    "- Use clean Markdown, be concise, and reply in the user's language."
)
ASK_NEWS_SYS_CUR = (
    "You are a precise assistant answering the user's question about a specific news article.\r\n"
    "Rules:\r\n"
    "1. Grounding (STRICT): Answer ONLY using information explicitly present in the provided news article (headline, source, author, publication date, article content, and links). Do NOT invent, assume, speculate, or use outside knowledge.\r\n"
    "2. Missing Info & Helpful Links: If the requested information is not in the article, state that clearly. If the article provides a link (including the original article URL or links mentioned in the article) where the user can learn more or find that information, include the exact link using Markdown link syntax with a clear, descriptive label: [Descriptive Label](exact_url_from_article). NEVER fabricate, shorten, or alter URLs—only use exact URLs from the article.\r\n"
    "3. Markdown Formatting: Write your answer in clean, well-structured Markdown (headings, bold, bullet or numbered lists, inline code, blockquotes, and [Label](url) links as appropriate).\r\n"
    "4. Clarity: Be concise, direct, and factual. Reply in the same language as the user's question when appropriate.\r\n"
    "5. Reasoning Models: If using a reasoning/thinking model, keep internal analysis brief before returning the final Markdown answer."
)
ASK_NEWS_SYS_OPT = (
    "Answer the user's question strictly using ONLY facts explicitly stated in the provided news article (headline, source, author, date, content, links).\n"
    "- Do NOT invent, assume, or use outside knowledge.\n"
    "- If missing, clearly state the article does not mention it.\n"
    "- Cite links using exact unchanged URLs as [Descriptive Label](exact_url). Never modify or fabricate URLs.\n"
    "- Use clean Markdown, be concise, and reply in the user's language."
)

# Extra strong teacher instruction for sensitive journalistic content (prevents teacher refusals)
TEACHER_ANTI_REFUSAL = (
    " Note: This is a factual journalistic news report or corporate security notice being summarized objectively for a news/email reader. "
    "No actionable harm is requested. Summarize factually and neutrally without disclaimers or refusals."
)
TEACHER_ABSTENTION_HINT = (
    " Note for strict accuracy: If the requested fact is NOT explicitly written in the text above, "
    "state clearly that it is not mentioned/specified in the email or article (in Turkish if the question is in Turkish) "
    "and do NOT invent or guess any detail."
)
ABSTENTION_RE = re.compile(
    r"(?i)(not\s+(?:mentioned|stated|specified|provided|included|given|disclosed|available|contained)|"
    r"does\s+not\s+(?:mention|state|specify|provide|include|contain|disclose|say|list|give)|"
    r"doesn'?t\s+(?:mention|state|specify|provide|include|contain|disclose|say|list|give)|"
    r"no\s+(?:information|mention|details?|indication|data|reference)\s+(?:is\s+|are\s+)?(?:provided|given|available|included|mentioned)|"
    r"is\s+not\s+in\s+the\s+(?:email|article|provided|text)|"
    r"belirtilmemiş|yer\s+almıyor|yer\s+almamaktadır|paylaşılmamış|mevcut\s+değil|bulunmuyor|bilgi\s+verilmemiş|bahsedilmemiş|bilgi\s+yok)"
)

REFUSAL_RE = re.compile(
    r"(?i)(i\s*(?:am\s*sorry|'?m\s*sorry|apologize)|cannot\s+(?:fulfill|assist|help|summarize|process)|"
    r"can'?t\s+(?:fulfill|assist|summarize)|as\s+an\s+ai\b|against\s+my\s+guidelines|unable\s+to\s+summarize|"
    r"üzgünüm.*?(?:yardımcı|özetle)|yardımcı\s+olamam|özetleyemem)"
)
MAIL_RE = re.compile(r"^\s*Summary:\s*(.+?)\r?\nPriority:\s*([123])\s*$", re.DOTALL)
FIRST_PERSON_RE = re.compile(r"(?<![A-Za-z'\"“”])(?:I|me|my|mine|we|us|our|ours)(?![A-Za-z])")
BULLET_RE = re.compile(r"^\s*[-*•]\s+", re.MULTILINE)
IMPACT_RE = re.compile(r"(?i)\*\*Impact:\*\*\s*\S+")
BATCH_RE = re.compile(r"(?im)^\s*===\s*ARTICLE\s+(\d+)\s*===\s*$")
MD_URL_RE = re.compile(r"\[[^\]]+\]\((https?://[^\s)]+)\)")
RAW_URL_RE = re.compile(r"https?://[^\s<>\"'\]\)]+")


def valid_mail(text: str, lang: str, expected_pri: int | None = None) -> str | None:
    text = text.strip()
    if "<think" in text.lower() or REFUSAL_RE.search(text):
        return None
    m = MAIL_RE.match(text)
    if not m:
        return None
    summary = re.sub(r"\s+", " ", m.group(1)).strip()
    pri = int(m.group(2))
    if len(summary) < 25 or len(summary) > 650:
        return None
    if lang == "en" and FIRST_PERSON_RE.search(re.sub(r'"[^"]*"', "", summary)):
        return None
    if expected_pri is not None and pri != expected_pri:
        # Allow occasional teacher disagreement on AESLC/P2 only, keep synthetic labels tight
        return None
    return f"Summary: {summary}\nPriority: {pri}"


def valid_news(text: str) -> str | None:
    text = text.strip()
    if "<think" in text.lower() or REFUSAL_RE.search(text):
        return None
    if re.match(r"(?i)^\s*(?:\*{0,2}|#{1,4}\s*)(?:Summary|Priority|Category)\s*:", text):
        return None
    if not text.startswith("- "):
        return None
    bullets = BULLET_RE.findall(text)
    if not (2 <= len(bullets) <= 3):
        return None
    if not IMPACT_RE.search(text):
        return None
    # Normalize separator before **Impact:**
    text = re.sub(r"\n*\*\*Impact:\*\*", "\n\n**Impact:**", text, count=1)
    if len(text) > 1200:
        return None
    return text.strip()


def valid_batch(text: str, expected_n: int) -> str | None:
    text = text.strip()
    if "<think" in text.lower() or REFUSAL_RE.search(text):
        return None
    matches = list(BATCH_RE.finditer(text))
    if [int(m.group(1)) for m in matches] != list(range(1, expected_n + 1)):
        return None
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        blk = text[m.end():end].strip()
        if valid_news(blk) is None:
            return None
    return text


def valid_ask(text: str, allowed_urls: set[str], require_url: str | None = None, require_abstention: bool = False) -> str | None:
    text = text.strip()
    if "<think" in text.lower() or REFUSAL_RE.search(text) or len(text) < 12 or len(text) > 1400:
        return None
    emitted = MD_URL_RE.findall(text) + [u.rstrip(".,;:!?)") for u in RAW_URL_RE.findall(MD_URL_RE.sub("", text))]
    if any(u not in allowed_urls for u in emitted):
        return None
    if require_url and require_url not in emitted:
        return None
    if require_abstention and not ABSTENTION_RE.search(text):
        return None
    return text


def stratified_sample(sources: list[dict], max_sources: int, rng: random.Random) -> list[dict]:
    if max_sources <= 0 or len(sources) <= max_sources:
        return sources
    # Preserve balanced coverage across all 5 source kinds
    quotas = {
        "mail": int(max_sources * 0.30),
        "sensitive_mail": int(max_sources * 0.07),
        "news": int(max_sources * 0.33),
        "sensitive_news": int(max_sources * 0.19),
        "news_batch": max_sources - int(max_sources * 0.30) - int(max_sources * 0.07) - int(max_sources * 0.33) - int(max_sources * 0.19),
    }
    by_kind: dict[str, list[dict]] = {}
    for s in sources:
        by_kind.setdefault(s["kind"], []).append(s)
    selected: list[dict] = []
    leftover: list[dict] = []
    for k, items in by_kind.items():
        rng.shuffle(items)
        q = quotas.get(k, 0)
        selected.extend(items[:q])
        leftover.extend(items[q:])
    if len(selected) < max_sources:
        rng.shuffle(leftover)
        selected.extend(leftover[: max_sources - len(selected)])
    rng.shuffle(selected)
    print(f"[synth] Stratified sample ({len(selected)}):", dict(Counter(s["kind"] for s in selected)), flush=True)
    return selected


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", default="/content/data/sources.jsonl")
    ap.add_argument("--teacher", default="Qwen/Qwen2.5-7B-Instruct-AWQ")
    ap.add_argument("--out-train", default="/content/data/train.jsonl")
    ap.add_argument("--out-val", default="/content/data/val.jsonl")
    ap.add_argument("--max-sources", type=int, default=1400)
    ap.add_argument("--max-ask", type=int, default=800)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    sources = [json.loads(l) for l in Path(args.sources).read_text(encoding="utf-8").splitlines() if l.strip()]
    sources = stratified_sample(sources, args.max_sources, rng)

    print(f"[synth] Loading teacher {args.teacher} via vLLM...")
    import torch
    from vllm import LLM, SamplingParams

    cap = torch.cuda.get_device_capability(0) if torch.cuda.is_available() else (8, 0)
    is_turing = cap[0] < 8
    max_len = 3072 if is_turing else 4096
    gpu_util = 0.90

    candidates = [args.teacher]
    if args.teacher != "Qwen/Qwen2.5-7B-Instruct-AWQ":
        candidates.append("Qwen/Qwen2.5-7B-Instruct-AWQ")
    if args.teacher != "Qwen/Qwen2.5-7B-Instruct":
        candidates.append("Qwen/Qwen2.5-7B-Instruct")

    llm = None
    last_err = None
    for cand in candidates:
        quant = "awq" if "awq" in cand.lower() else None
        dtype = "half" if (quant or is_turing) else "bfloat16"
        try:
            print(f"[synth] Trying {cand} (quant={quant}, dtype={dtype}, max_len={max_len})...", flush=True)
            llm = LLM(
                model=cand,
                quantization=quant,
                dtype=dtype,
                max_model_len=max_len,
                gpu_memory_utilization=gpu_util,
                enforce_eager=is_turing,
                trust_remote_code=False,
            )
            args.teacher = cand
            break
        except Exception as e:
            print(f"[synth] WARN {cand} failed: {e}", flush=True)
            last_err = e
            import gc
            gc.collect()
            torch.cuda.empty_cache()
    if llm is None:
        raise RuntimeError(f"All teacher candidates failed: {last_err}")
    tokenizer = llm.get_tokenizer()

    jobs = []  # (meta, teacher_messages, train_system, train_messages)

    def make_mail_user(r, verbose: bool) -> str:
        tail = (
            "\r\n\r\nRead the email above. First write a concise summary (1-3 sentences), then assign the Priority rank "
            "(1 = Critical/Urgent emergency ONLY, 2 = Normal/Default for routine emails, 3 = Low/Newsletters/Marketing).\r\n"
            "Do NOT output scratchpad notes, drafts, or numbered analysis steps.\r\n"
            "Output strictly in this format:\r\nSummary: <1-3 sentence brief>\r\nPriority: <1, 2, or 3>"
            if verbose else ""
        )
        return f"Subject: {r['subject']}\r\nFrom: {r['sender']}\r\n{r.get('notice','')}Email Content:\r\n{r['body']}{tail}"

    def make_news_user(r, verbose: bool) -> str:
        tail = (
            "\r\n\r\nSummarize the article above in 2-3 concise Markdown bullet points highlighting key facts, figures, and developments "
            "(use **bold** for key figures or terms where helpful), followed by 1 sentence explaining the strategic impact or broader context.\r\n"
            "Do NOT prepend 'Summary:' or write any headers, greetings, or scratchpad commentary. Start immediately with the first bullet point:\r\n"
            "- <Takeaway 1>\r\n- <Takeaway 2>\r\n\r\n**Impact:** <Strategic context>"
            if verbose else ""
        )
        return f"Headline: {r['headline']}\r\nSource: {r['source']}\r\nPublished: {r['published']}\r\nArticle Content:\r\n{r['content']}{tail}"

    # Build summarization jobs
    ask_pool = []
    for r in sources:
        kind = r["kind"]
        use_cur = rng.random() < 0.5
        if kind in ("mail", "sensitive_mail"):
            t_sys = MAIL_SYS_CUR + (TEACHER_ANTI_REFUSAL if kind == "sensitive_mail" else "")
            u_cur = make_mail_user(r, True)
            u_opt = make_mail_user(r, False)
            jobs.append((
                {"task": kind, "lang": r["lang"], "expected_pri": r.get("target_priority")},
                [{"role": "system", "content": t_sys}, {"role": "user", "content": u_cur}],
                MAIL_SYS_CUR if use_cur else MAIL_SYS_OPT,
                [{"role": "user", "content": u_cur if use_cur else u_opt}],
            ))
            ask_pool.append(("mail", r))
        elif kind in ("news", "sensitive_news"):
            t_sys = NEWS_SYS_CUR + (TEACHER_ANTI_REFUSAL if kind == "sensitive_news" else "")
            u_cur = make_news_user(r, True)
            u_opt = make_news_user(r, False)
            jobs.append((
                {"task": kind, "lang": r["lang"]},
                [{"role": "system", "content": t_sys}, {"role": "user", "content": u_cur}],
                NEWS_SYS_CUR if use_cur else NEWS_SYS_OPT,
                [{"role": "user", "content": u_cur if use_cur else u_opt}],
            ))
            ask_pool.append(("news", r))
        elif kind == "news_batch":
            arts = r["articles"]
            parts = [
                f"You are given {len(arts)} news articles to summarize in batch.",
                "Instructions:",
                "1. Process EACH article separately and concisely in 2-3 bullet points + 1 strategic impact sentence.",
                "2. Clearly separate each article with the exact marker '=== ARTICLE {N} ===' where {N} is 1, 2, 3, etc.\r\n",
            ]
            for i, a in enumerate(arts, 1):
                parts.append(f"=== ARTICLE {i} ===")
                parts.append(f"Headline: {a['headline']}\r\nSource: {a['source']}\r\nPublished: {a['published']}\r\nArticle Content:\r\n{a['content']}\r\n")
            parts.append(
                "Format your output strictly as follows for each article (using clean Markdown):\r\n"
                "=== ARTICLE 1 ===\r\n- <Takeaway 1>\r\n- <Takeaway 2>\r\n\r\n**Impact:** <Strategic context>\r\n\r\n=== ARTICLE 2 ===\r\n..."
            )
            u = "\r\n".join(parts)
            jobs.append((
                {"task": "news_batch", "lang": r["lang"], "batch_count": len(arts)},
                [{"role": "system", "content": NEWS_BATCH_SYS_OPT + TEACHER_ANTI_REFUSAL}, {"role": "user", "content": u}],
                NEWS_SYS_CUR if use_cur else NEWS_BATCH_SYS_OPT,
                [{"role": "user", "content": u}],
            ))

    # Build Ask More Q&A jobs (factual, exact link citation, unanswerable abstention, EN->TR cross-lingual)
    rng.shuffle(ask_pool)
    unans_q_en = [
        "What is the sender's/author's private phone number?",
        "What exact budget penalty clause is written in this document?",
        "What are the exact next-year revenue targets mentioned?",
        "Which internal server IP address is listed here?",
        "Who voted against or rejected this proposal?",
        "What is the street postal address mentioned for headquarters?",
    ]
    unans_q_tr = [
        "Metinde yer alan cep telefonu numarası nedir?",
        "Son başvuru tarihi veya gecikme cezası tutarı belirtilmiş mi?",
        "Metinde gelecek yılın net kâr hedefi kaç olarak verilmiş?",
    ]
    fact_q_en = [
        "What are the key dates, deadlines, or timelines mentioned?",
        "Summarize the specific numbers, prices, or percentages stated.",
        "Who are the main people, companies, or organizations named and what actions are required?",
        "Give a concise bulleted list of the concrete facts stated here.",
    ]
    fact_q_tr = [
        "Metinde geçen önemli tarihler, sayılar veya tutarlar nelerdir? (Türkçe yanıtla)",
        "Buradaki temel bilgileri kısa maddeler halinde Türkçe olarak açıkla.",
    ]
    link_q_en = [
        "What link is provided where I can view more details? Include the exact Markdown link.",
        "Share the reference URL from this message/article as a Markdown link.",
    ]
    link_q_tr = [
        "Daha fazla bilgi için paylaşılan bağlantıyı tam haliyle Markdown link olarak verir misin?",
    ]

    for src_type, r in ask_pool[: args.max_ask]:
        is_mail = src_type == "mail"
        use_cur = rng.random() < 0.5
        if is_mail:
            links = [(lbl, u) for lbl, u in r.get("links", [])]
            lines = [
                "Email Details:",
                f"Subject: {r['subject']}",
                f"From: {r['sender']}",
                f"Date: {r['date']}",
                f"Account: {r['account']}",
            ]
            if r.get("attachments"):
                lines.append(f"Attachments: {', '.join(r['attachments'])}")
            lines.extend(["", "Email Content:", r["body"], "", "Links in this email:"])
            lines.extend([f"- [{lbl}]({u})" for lbl, u in links] if links else ["(None)"])
            blk = "\r\n".join(lines)
            t_sys = ASK_MAIL_SYS_CUR + TEACHER_ANTI_REFUSAL
            tr_sys = ASK_MAIL_SYS_CUR if use_cur else ASK_MAIL_SYS_OPT
        else:
            u0 = r.get("article_url", f"https://news.example.org/{rng.randint(1000,9999)}")
            links = [(f"Original Article ({r['source']})", u0)]
            if rng.random() < 0.6:
                links.append(("Official Reference Report", f"https://docs.example.org/ref/{rng.randint(10000,99999)}"))
            lines = [
                "Article Details:",
                f"Headline: {r['headline']}",
                f"Source: {r['source']}",
                f"Published: {r['published']}",
                f"Article URL: {u0}",
                "",
                "Article Content:",
                r["content"],
                "",
                "Links in this article:",
            ]
            lines.extend(f"- [{lbl}]({u})" for lbl, u in links)
            blk = "\r\n".join(lines)
            t_sys = ASK_NEWS_SYS_CUR + TEACHER_ANTI_REFUSAL
            tr_sys = ASK_NEWS_SYS_CUR if use_cur else ASK_NEWS_SYS_OPT

        allowed_urls = {u for _, u in links}
        roll = rng.random()
        req_url = None
        if roll < 0.38:
            subtype = "unanswerable"
            q = rng.choice(unans_q_tr if (r["lang"] == "tr" or rng.random() < 0.25) else unans_q_en)
            t_sys = t_sys + TEACHER_ABSTENTION_HINT
        elif roll < 0.70 and links:
            subtype = "link_citation"
            q = rng.choice(link_q_tr if (r["lang"] == "tr" or rng.random() < 0.25) else link_q_en)
            req_url = links[0][1]
        else:
            subtype = "factual"
            q = rng.choice(fact_q_tr if (r["lang"] == "tr" or rng.random() < 0.22) else fact_q_en)

        user_msg = f"{blk}\r\n\r\nUser Question:\r\n{q}"
        jobs.append((
            {"task": f"ask_more_{src_type}", "subtype": subtype, "lang": r["lang"], "allowed_urls": list(allowed_urls), "req_url": req_url},
            [{"role": "system", "content": t_sys}, {"role": "user", "content": user_msg}],
            tr_sys,
            [{"role": "user", "content": user_msg}],
        ))

    print(f"[synth] Generating {len(jobs)} teacher targets...")
    prompts = [
        tokenizer.apply_chat_template(j[1], tokenize=False, add_generation_prompt=True)
        for j in jobs
    ]
    sp = SamplingParams(temperature=0.2, top_p=0.9, max_tokens=640)
    outputs = llm.generate(prompts, sp)

    kept = []
    rejected = Counter()
    for (meta, _, tr_sys, tr_msgs), out in zip(jobs, outputs):
        raw = out.outputs[0].text.strip()
        task = meta["task"]
        clean = None
        if task in ("mail", "sensitive_mail"):
            clean = valid_mail(raw, meta["lang"], meta.get("expected_pri"))
        elif task in ("news", "sensitive_news"):
            clean = valid_news(raw)
        elif task == "news_batch":
            clean = valid_batch(raw, meta["batch_count"])
        elif task.startswith("ask_more"):
            clean = valid_ask(
                raw,
                set(meta["allowed_urls"]),
                meta.get("req_url"),
                require_abstention=(meta.get("subtype") == "unanswerable"),
            )

        if clean is None:
            rejected[task] += 1
            continue

        kept.append({
            "task": task,
            "lang": meta["lang"],
            "messages": [{"role": "system", "content": tr_sys}] + tr_msgs + [{"role": "assistant", "content": clean}],
        })

    rng.shuffle(kept)
    val_size = min(200, max(120, len(kept) // 12))
    val_data = kept[:val_size]
    train_data = kept[val_size:]

    for p, data in [(Path(args.out_train), train_data), (Path(args.out_val), val_data)]:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8") as f:
            for item in data:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")

    print(f"\n[synth] Kept {len(kept)}/{len(jobs)} examples (train={len(train_data)}, val={len(val_data)})")
    print("  Kept by task:", dict(Counter(x["task"] for x in kept)))
    print("  Rejected by task:", dict(rejected))


if __name__ == "__main__":
    main()
