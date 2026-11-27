"""Unit tests for Flashback's search_history script."""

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

from scripts.search_history import main, redact_secrets, search_chats  # noqa: E402

SAMPLE_CHATS_DIR = REPO_ROOT / "sample_chats"


class TestFlashbackSearch(unittest.TestCase):
    """Verify keyword ranking, date filtering, secret redaction, and empty results."""

    def test_keyword_ranking_json_and_markdown(self) -> None:
        ec2_results = search_chats(SAMPLE_CHATS_DIR, "flask gunicorn nginx")
        self.assertGreaterEqual(len(ec2_results), 1)
        self.assertEqual(ec2_results[0]["title"], "EC2 Flask & Gunicorn 504 Timeout Fix")

        pg_results = search_chats(SAMPLE_CHATS_DIR, "pgvector hnsw")
        self.assertGreaterEqual(len(pg_results), 1)
        self.assertEqual(pg_results[0]["title"], "PostgreSQL pgvector HNSW Index Setup")

        kicad_results = search_chats(SAMPLE_CHATS_DIR, "kicad usb-c")
        self.assertGreaterEqual(len(kicad_results), 1)
        self.assertEqual(kicad_results[0]["title"], "KiCad 4-Layer ESP32-S3 PCB Review Notes")

    def test_ranking_prefers_higher_frequency_and_recency(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "older.json").write_text(
                json.dumps(
                    {
                        "title": "Old Cache Note",
                        "updated_at": "2026-01-10T00:00:00Z",
                        "messages": [{"role": "user", "content": "redis cache"}],
                    }
                ),
                encoding="utf-8",
            )
            (tmp_path / "newer.json").write_text(
                json.dumps(
                    {
                        "title": "New Cache Note",
                        "updated_at": "2026-11-01T00:00:00Z",
                        "messages": [{"role": "user", "content": "redis cache"}],
                    }
                ),
                encoding="utf-8",
            )
            (tmp_path / "frequent.json").write_text(
                json.dumps(
                    {
                        "title": "Redis Cache Tuning",
                        "updated_at": "2026-06-01T00:00:00Z",
                        "messages": [
                            {"role": "user", "content": "redis cache eviction"},
                            {"role": "assistant", "content": "tune redis cache maxmemory"},
                        ],
                    }
                ),
                encoding="utf-8",
            )

            results = search_chats(tmp_path, "redis cache", limit=3)
            titles = [r["title"] for r in results]
            self.assertEqual(titles[0], "Redis Cache Tuning")
            self.assertEqual(titles[1], "New Cache Note")
            self.assertEqual(titles[2], "Old Cache Note")

    def test_date_filtering_after(self) -> None:
        nov_only = search_chats(
            SAMPLE_CHATS_DIR,
            "flask pgvector kicad",
            after="2026-11-01",
        )
        self.assertEqual(len(nov_only), 1)
        self.assertEqual(nov_only[0]["title"], "PostgreSQL pgvector HNSW Index Setup")

        oct_and_nov = search_chats(
            SAMPLE_CHATS_DIR,
            "flask pgvector kicad",
            after="2026-10-01",
        )
        titles = {r["title"] for r in oct_and_nov}
        self.assertEqual(
            titles,
            {
                "PostgreSQL pgvector HNSW Index Setup",
                "EC2 Flask & Gunicorn 504 Timeout Fix",
            },
        )

        future = search_chats(
            SAMPLE_CHATS_DIR,
            "flask pgvector kicad",
            after="2027-01-01",
        )
        self.assertEqual(future, [])

    def test_secret_redaction(self) -> None:
        ec2_results = search_chats(SAMPLE_CHATS_DIR, "Bearer OpenAI webhook")
        self.assertEqual(len(ec2_results), 1)
        joined_snippets = " ".join(ec2_results[0]["snippets"])
        self.assertNotIn("sk-proj-syntheticTestKey1234567890abcd", joined_snippets)
        self.assertNotIn("syntheticTestToken987654", joined_snippets)
        self.assertIn("[REDACTED_API_KEY]", joined_snippets)
        self.assertIn("[REDACTED_TOKEN]", joined_snippets)

        pg_results = search_chats(SAMPLE_CHATS_DIR, "postgresql staging")
        self.assertEqual(len(pg_results), 1)
        pg_snippets = " ".join(pg_results[0]["snippets"])
        self.assertNotIn("Sup3rS3cretDBPass!", pg_snippets)
        self.assertIn("postgresql://[REDACTED]:[REDACTED]@db.internal:5432/embeddings", pg_snippets)

        direct = redact_secrets("api_key=my_super_secret_12345")
        self.assertNotIn("my_super_secret_12345", direct)
        self.assertIn("[REDACTED]", direct)

    def test_empty_result_handling_and_cli_json(self) -> None:
        empty = search_chats(SAMPLE_CHATS_DIR, "zxqv_nonexistent_term")
        self.assertEqual(empty, [])

        stdout_buf = io.StringIO()
        with redirect_stdout(stdout_buf):
            exit_code = main(
                [
                    "--dir",
                    str(SAMPLE_CHATS_DIR),
                    "--query",
                    "zxqv_nonexistent_term",
                    "--limit",
                    "5",
                ]
            )
        self.assertEqual(exit_code, 0)
        payload = json.loads(stdout_buf.getvalue())
        self.assertEqual(payload["count"], 0)
        self.assertEqual(payload["results"], [])


if __name__ == "__main__":
    unittest.main()
