"""Unit tests for Flashback's import_exports script."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.import_exports import import_conversations, main  # noqa: E402


class TestImportExports(unittest.TestCase):
    """Verify ChatGPT and Claude export conversion and secret redaction."""

    def test_import_chatgpt_export_with_redaction(self) -> None:
        chatgpt_payload = [
            {
                "title": "Docker Redis Cache Setup",
                "update_time": 1762767900,
                "current_node": "node-3",
                "mapping": {
                    "node-0": {
                        "id": "node-0",
                        "parent": None,
                        "children": ["node-1"],
                        "message": None,
                    },
                    "node-1": {
                        "id": "node-1",
                        "parent": "node-0",
                        "children": ["node-2"],
                        "message": {
                            "author": {"role": "user"},
                            "content": {
                                "content_type": "text",
                                "parts": [
                                    "How do I connect Redis with token sk-proj-mockKey1234567890abcdef?"
                                ],
                            },
                        },
                    },
                    "node-2": {
                        "id": "node-2",
                        "parent": "node-1",
                        "children": ["node-3"],
                        "message": {
                            "author": {"role": "assistant"},
                            "content": {
                                "content_type": "text",
                                "parts": [
                                    "Use `Authorization: Bearer mockBearerToken987654321` in the header."
                                ],
                            },
                        },
                    },
                    "node-3": {
                        "id": "node-3",
                        "parent": "node-2",
                        "children": [],
                        "message": {
                            "author": {"role": "system"},
                            "content": {"content_type": "text", "parts": ["system note"]},
                        },
                    },
                },
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            export_file = tmp_path / "conversations.json"
            out_dir = tmp_path / "chats"
            export_file.write_text(json.dumps(chatgpt_payload), encoding="utf-8")

            written = import_conversations(export_file, out_dir)
            self.assertEqual(len(written), 1)

            data = json.loads(written[0].read_text(encoding="utf-8"))
            self.assertEqual(data["title"], "Docker Redis Cache Setup")
            self.assertRegex(data["updated_at"], r"^\d{4}-\d{2}-\d{2}T")
            self.assertEqual(len(data["messages"]), 2)
            self.assertEqual(data["messages"][0]["role"], "user")
            self.assertNotIn("sk-proj-mockKey1234567890abcdef", data["messages"][0]["content"])
            self.assertIn("[REDACTED_API_KEY]", data["messages"][0]["content"])
            self.assertEqual(data["messages"][1]["role"], "assistant")
            self.assertNotIn("mockBearerToken987654321", data["messages"][1]["content"])
            self.assertIn("[REDACTED_TOKEN]", data["messages"][1]["content"])

    def test_import_claude_export_and_cli(self) -> None:
        claude_payload = [
            {
                "name": "FastAPI Rate Limiter Design",
                "updated_at": "2026-11-12T10:30:00Z",
                "chat_messages": [
                    {
                        "sender": "human",
                        "text": "Should we use slowapi with postgresql://app:TopSecretPass99@localhost:5432/db?",
                    },
                    {
                        "sender": "assistant",
                        "content": [
                            {
                                "type": "text",
                                "text": "Use Redis-backed sliding window limits instead of Postgres.",
                            }
                        ],
                    },
                ],
            }
        ]

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            export_file = tmp_path / "claude_conversations.json"
            out_dir = tmp_path / "chats"
            export_file.write_text(json.dumps(claude_payload), encoding="utf-8")

            stdout_buf = io.StringIO()
            with redirect_stdout(stdout_buf):
                exit_code = main(["--input", str(export_file), "--out", str(out_dir)])

            self.assertEqual(exit_code, 0)
            summary = json.loads(stdout_buf.getvalue())
            self.assertEqual(summary["imported_count"], 1)

            out_file = Path(summary["files"][0])
            data = json.loads(out_file.read_text(encoding="utf-8"))
            self.assertEqual(data["title"], "FastAPI Rate Limiter Design")
            self.assertEqual(data["updated_at"], "2026-11-12T10:30:00Z")
            self.assertEqual(len(data["messages"]), 2)
            self.assertEqual(data["messages"][0]["role"], "user")
            self.assertNotIn("TopSecretPass99", data["messages"][0]["content"])
            self.assertIn("postgresql://[REDACTED]:[REDACTED]@localhost:5432/db", data["messages"][0]["content"])
            self.assertEqual(data["messages"][1]["role"], "assistant")
            self.assertIn("Redis-backed sliding window", data["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
