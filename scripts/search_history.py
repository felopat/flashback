#!/usr/bin/env python3
"""Zero-dependency search script for Flashback chat history archives."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any


SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # OpenAI / Stripe style secret keys (e.g., sk-..., sk-proj-..., sk-live-...)
    (re.compile(r"\bsk-[A-Za-z0-9_-]{8,}"), "[REDACTED_API_KEY]"),
    # HTTP Bearer tokens
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]{8,}", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
    # GitHub personal access / fine-grained tokens
    (re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{10,}|github_pat_[A-Za-z0-9_]{10,})"), "[REDACTED_GITHUB_TOKEN]"),
    # AWS Access Key IDs
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    # Connection strings with embedded credentials (e.g., postgresql://user:pass@host)
    (re.compile(r"(://)([^:\s/@]+):([^@\s/]+)(@)"), r"\1[REDACTED]:[REDACTED]\4"),
    # Generic key/secret/token/password assignments
    (
        re.compile(
            r"\b(api[_-]?key|secret|token|password|passwd|auth[_-]?token)\b"
            r"(\s*[:=]\s*)([\"']?)([A-Za-z0-9._\-+/=]{8,})\3",
            re.IGNORECASE,
        ),
        r"\1\2\3[REDACTED]\3",
    ),
]

DATE_PREFIX_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
KEYWORD_RE = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*")


def redact_secrets(text: str) -> str:
    """Redact common API keys, Bearer tokens, and credentials from text."""
    redacted = text
    for pattern, replacement in SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    return redacted


def extract_keywords(query: str) -> list[str]:
    """Extract unique lowercase search keywords from a query string."""
    seen: set[str] = set()
    keywords: list[str] = []
    for token in KEYWORD_RE.findall(query.lower()):
        if token not in seen:
            seen.add(token)
            keywords.append(token)
    return keywords


def normalize_date(value: str) -> str:
    """Return YYYY-MM-DD prefix if present, otherwise an empty string."""
    match = DATE_PREFIX_RE.match(value.strip())
    return match.group(1) if match else ""


def _fallback_mtime(path: Path) -> str:
    """Return file modification date in YYYY-MM-DD (UTC)."""
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")


def parse_json_chat(path: Path) -> dict[str, Any] | None:
    """Parse a .json chat log into normalized metadata and message segments."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None

    if isinstance(raw, dict):
        title = str(raw.get("title") or path.stem)
        updated_at = str(raw.get("updated_at") or _fallback_mtime(path))
        raw_messages = raw.get("messages", [])
    elif isinstance(raw, list):
        title = path.stem
        updated_at = _fallback_mtime(path)
        raw_messages = raw
    else:
        return None

    segments: list[str] = []
    for msg in raw_messages:
        if not isinstance(msg, dict):
            continue
        role = str(msg.get("role") or "unknown").strip()
        content = str(msg.get("content") or "").strip()
        if content:
            segments.append(f"[{role}] {content}")

    return {
        "title": title,
        "updated_at": updated_at,
        "date": normalize_date(updated_at),
        "path": str(path),
        "segments": segments,
    }


def parse_md_chat(path: Path) -> dict[str, Any] | None:
    """Parse a .md chat transcript into normalized metadata and text segments."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None

    title = path.stem
    updated_at = ""
    body = text

    # Parse optional YAML frontmatter
    fm_match = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.DOTALL)
    if fm_match:
        frontmatter, body = fm_match.group(1), fm_match.group(2)
        for line in frontmatter.splitlines():
            if ":" not in line:
                continue
            key, val = line.split(":", 1)
            key = key.strip().lower()
            val = val.strip().strip("\"'")
            if key == "title" and val:
                title = val
            elif key in {"updated_at", "date"} and val:
                updated_at = val
    else:
        # Fallback: inspect leading Markdown heading and inline date metadata
        heading_match = re.search(r"^#\s+(.+)$", body, re.MULTILINE)
        if heading_match:
            title = heading_match.group(1).strip()
        date_match = re.search(
            r"^(?:updated_at|date)\s*:\s*([^\n]+)$", body, re.IGNORECASE | re.MULTILINE
        )
        if date_match:
            updated_at = date_match.group(1).strip()

    if not updated_at:
        updated_at = _fallback_mtime(path)

    segments = [block.strip() for block in re.split(r"\n\s*\n", body) if block.strip()]
    return {
        "title": title,
        "updated_at": updated_at,
        "date": normalize_date(updated_at),
        "path": str(path),
        "segments": segments,
    }


def _make_snippet(segment: str, keywords: list[str], max_len: int = 260) -> str:
    """Extract a concise, redacted snippet centered around the first keyword hit."""
    collapsed = " ".join(segment.split())
    lowered = collapsed.lower()

    first_idx = -1
    for kw in keywords:
        idx = lowered.find(kw)
        if idx != -1 and (first_idx == -1 or idx < first_idx):
            first_idx = idx

    if len(collapsed) <= max_len:
        excerpt = collapsed
    elif first_idx == -1:
        excerpt = collapsed[: max_len - 3].rstrip() + "..."
    else:
        half = max_len // 2
        start = max(0, first_idx - half)
        end = min(len(collapsed), start + max_len)
        if end - start < max_len:
            start = max(0, end - max_len)
        excerpt = collapsed[start:end].strip()
        if start > 0:
            excerpt = "..." + excerpt
        if end < len(collapsed):
            excerpt = excerpt.rstrip() + "..."

    return redact_secrets(excerpt)


def _score_document(
    doc: dict[str, Any], keywords: list[str]
) -> tuple[int, int, list[str], list[str]]:
    """Score a parsed chat document and return (distinct_hits, weighted_hits, matched_kws, snippets)."""
    title_lower = doc["title"].lower()
    body_lower = "\n".join(doc["segments"]).lower()

    matched_kws: list[str] = []
    weighted_hits = 0

    for kw in keywords:
        pattern = re.compile(re.escape(kw))
        title_count = len(pattern.findall(title_lower))
        body_count = len(pattern.findall(body_lower))
        if title_count > 0 or body_count > 0:
            matched_kws.append(kw)
            weighted_hits += title_count * 2 + body_count

    if not matched_kws:
        return 0, 0, [], []

    snippets: list[str] = []
    seen_snippets: set[str] = set()
    for segment in doc["segments"]:
        seg_lower = segment.lower()
        if any(kw in seg_lower for kw in matched_kws):
            snippet = _make_snippet(segment, matched_kws)
            if snippet not in seen_snippets:
                seen_snippets.add(snippet)
                snippets.append(snippet)
            if len(snippets) >= 3:
                break

    if not snippets and doc["segments"]:
        snippets.append(_make_snippet(doc["segments"][0], matched_kws))

    return len(matched_kws), weighted_hits, matched_kws, snippets


def search_chats(
    directory: Path,
    query: str,
    limit: int = 5,
    after: str | None = None,
) -> list[dict[str, Any]]:
    """Search .json and .md chat logs in directory, returning ranked redacted results."""
    if not directory.exists() or not directory.is_dir():
        return []

    keywords = extract_keywords(query)
    if not keywords or limit <= 0:
        return []

    after_norm = normalize_date(after) if after else ""
    scored_results: list[tuple[tuple[int, int, str, str], dict[str, Any]]] = []

    files = sorted(
        p for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in {".json", ".md"}
    )

    for path in files:
        doc = parse_json_chat(path) if path.suffix.lower() == ".json" else parse_md_chat(path)
        if doc is None:
            continue

        if after_norm:
            if not doc["date"] or doc["date"] < after_norm:
                continue

        distinct_hits, weighted_hits, matched_kws, snippets = _score_document(doc, keywords)
        if distinct_hits == 0:
            continue

        sort_key = (distinct_hits, weighted_hits, doc["date"], doc["updated_at"])
        result = {
            "title": redact_secrets(doc["title"]),
            "updated_at": doc["updated_at"],
            "path": doc["path"],
            "score": weighted_hits,
            "matched_keywords": matched_kws,
            "snippets": snippets,
        }
        scored_results.append((sort_key, result))

    scored_results.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored_results[:limit]]


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Search past .json and .md chat logs for Flashback."
    )
    parser.add_argument(
        "--dir",
        required=True,
        help="Directory containing .json or .md chat logs.",
    )
    parser.add_argument(
        "--query",
        required=True,
        help="Search query (2-4 keywords recommended).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Maximum number of results to return (default: 5).",
    )
    parser.add_argument(
        "--after",
        default=None,
        help="Optional YYYY-MM-DD date filter (inclusive).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.after is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.after):
        parser.error("--after must be in YYYY-MM-DD format")

    results = search_chats(
        directory=Path(args.dir),
        query=args.query,
        limit=args.limit,
        after=args.after,
    )

    payload = {
        "query": args.query,
        "after": args.after,
        "count": len(results),
        "results": results,
    }
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
