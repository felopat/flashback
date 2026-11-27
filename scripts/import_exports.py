#!/usr/bin/env python3
"""Convert ChatGPT and Claude conversation exports into Flashback JSON logs."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from search_history import redact_secrets  # noqa: E402


def _format_timestamp(value: Any) -> str:
    """Normalize a Unix timestamp or ISO-8601 string to an ISO-8601 UTC string."""
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return datetime.now(tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slugify(text: str, max_len: int = 50) -> str:
    """Convert a conversation title into a safe filename slug."""
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return (slug[:max_len].strip("_")) or "untitled_chat"


def _extract_chatgpt_text(content: Any) -> str:
    """Extract plain text from a ChatGPT message content object."""
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts")
    if isinstance(parts, list):
        text_parts: list[str] = []
        for part in parts:
            if isinstance(part, str) and part.strip():
                text_parts.append(part.strip())
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                text_parts.append(part["text"].strip())
        if text_parts:
            return "\n".join(text_parts)
    if isinstance(content.get("text"), str):
        return content["text"].strip()
    return ""


def _ordered_chatgpt_nodes(conv: dict[str, Any]) -> list[dict[str, Any]]:
    """Reconstruct linear message nodes from a ChatGPT mapping tree."""
    mapping = conv.get("mapping")
    if not isinstance(mapping, dict) or not mapping:
        return []

    current_node = conv.get("current_node")
    if isinstance(current_node, str) and current_node in mapping:
        chain: list[dict[str, Any]] = []
        seen: set[str] = set()
        cursor: str | None = current_node
        while cursor and cursor in mapping and cursor not in seen:
            seen.add(cursor)
            node = mapping[cursor]
            if isinstance(node, dict):
                chain.append(node)
                parent = node.get("parent")
                cursor = parent if isinstance(parent, str) else None
            else:
                break
        chain.reverse()
        return chain

    # Fallback when current_node is omitted: DFS from root nodes
    roots = [
        node_id
        for node_id, node in mapping.items()
        if isinstance(node, dict) and (not node.get("parent") or node.get("parent") not in mapping)
    ]
    ordered: list[dict[str, Any]] = []
    visited: set[str] = set()

    def _visit(node_id: str) -> None:
        if node_id in visited or node_id not in mapping:
            return
        visited.add(node_id)
        node = mapping[node_id]
        if not isinstance(node, dict):
            return
        ordered.append(node)
        children = node.get("children") or []
        if isinstance(children, list):
            for child_id in children:
                if isinstance(child_id, str):
                    _visit(child_id)

    for root_id in roots:
        _visit(root_id)
    return ordered


def convert_chatgpt_conversation(conv: dict[str, Any]) -> dict[str, Any]:
    """Convert a single ChatGPT conversation object to Flashback format."""
    raw_title = str(conv.get("title") or "Untitled Chat").strip()
    updated_at = _format_timestamp(conv.get("update_time") or conv.get("create_time"))

    messages: list[dict[str, str]] = []
    for node in _ordered_chatgpt_nodes(conv):
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue
        author = msg.get("author") or {}
        role = str(author.get("role") or "").strip().lower()
        if role not in {"user", "assistant"}:
            continue
        text = _extract_chatgpt_text(msg.get("content"))
        if not text:
            continue
        messages.append({"role": role, "content": redact_secrets(text)})

    return {
        "title": redact_secrets(raw_title),
        "updated_at": updated_at,
        "messages": messages,
    }


def _extract_claude_text(msg: dict[str, Any]) -> str:
    """Extract plain text from a Claude chat_messages item."""
    if isinstance(msg.get("text"), str) and msg["text"].strip():
        return msg["text"].strip()
    content = msg.get("content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text")
                if isinstance(text, str) and text.strip():
                    parts.append(text.strip())
        return "\n".join(parts)
    return ""


def convert_claude_conversation(conv: dict[str, Any]) -> dict[str, Any]:
    """Convert a single Claude conversation object to Flashback format."""
    raw_title = str(conv.get("name") or conv.get("title") or "Untitled Chat").strip()
    updated_at = _format_timestamp(conv.get("updated_at") or conv.get("created_at"))

    messages: list[dict[str, str]] = []
    raw_messages = conv.get("chat_messages") or []
    if isinstance(raw_messages, list):
        for msg in raw_messages:
            if not isinstance(msg, dict):
                continue
            sender = str(msg.get("sender") or msg.get("role") or "").strip().lower()
            role = "user" if sender in {"human", "user"} else "assistant" if sender == "assistant" else ""
            if not role:
                continue
            text = _extract_claude_text(msg)
            if not text:
                continue
            messages.append({"role": role, "content": redact_secrets(text)})

    return {
        "title": redact_secrets(raw_title),
        "updated_at": updated_at,
        "messages": messages,
    }


def detect_export_format(conversations: list[dict[str, Any]]) -> str:
    """Detect whether a conversations list is ChatGPT or Claude format."""
    for item in conversations:
        if not isinstance(item, dict):
            continue
        if "mapping" in item:
            return "chatgpt"
        if "chat_messages" in item:
            return "claude"
    raise ValueError("Unable to detect export format (expected 'mapping' or 'chat_messages').")


def import_conversations(
    input_path: Path,
    out_dir: Path,
    export_format: str = "auto",
) -> list[Path]:
    """Import conversations.json into individual redacted Flashback JSON files."""
    raw = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Export file must contain a top-level JSON array of conversations.")

    fmt = detect_export_format(raw) if export_format == "auto" else export_format
    out_dir.mkdir(parents=True, exist_ok=True)

    written_paths: list[Path] = []
    used_names: set[str] = set()

    for conv in raw:
        if not isinstance(conv, dict):
            continue
        converted = (
            convert_chatgpt_conversation(conv)
            if fmt == "chatgpt"
            else convert_claude_conversation(conv)
        )
        if not converted["messages"]:
            continue

        base_slug = _slugify(converted["title"])
        candidate = f"{base_slug}.json"
        counter = 2
        while candidate in used_names or (out_dir / candidate).exists():
            candidate = f"{base_slug}_{counter}.json"
            counter += 1
        used_names.add(candidate)

        dest = out_dir / candidate
        dest.write_text(json.dumps(converted, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written_paths.append(dest)

    return written_paths


def build_parser() -> argparse.ArgumentParser:
    """Build CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Import ChatGPT or Claude conversations.json exports into Flashback JSON files."
    )
    parser.add_argument(
        "--input",
        required=True,
        help="Path to ChatGPT or Claude conversations.json export file.",
    )
    parser.add_argument(
        "--out",
        default="./chats",
        help="Output directory for converted .json files (default: ./chats).",
    )
    parser.add_argument(
        "--format",
        choices=["auto", "chatgpt", "claude"],
        default="auto",
        help="Export format (default: auto).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)

    written = import_conversations(
        input_path=Path(args.input),
        out_dir=Path(args.out),
        export_format=args.format,
    )
    print(json.dumps({"imported_count": len(written), "files": [str(p) for p in written]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
