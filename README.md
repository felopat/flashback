# Flashback

Flashback is a lightweight, zero-dependency AI agent skill for searching past chat conversations (`.json` logs and `.md` transcripts) on demand. Instead of stuffing old conversations into your context window, Flashback lets an agent extract 2–4 keywords, query local archives, verify recency, and cite exact session titles and dates—with automatic secret redaction.

## Folder Layout

```text
flashback/
├── SKILL.md                   # Agent skill instructions & security rules
├── scripts/
│   ├── search_history.py      # Zero-dependency Python 3 search & redaction CLI
│   └── import_exports.py      # Convert ChatGPT/Claude exports into ./chats
├── sample_chats/              # Synthetic .json and .md logs for testing
│   ├── ec2_flask_fix.json
│   ├── postgres_pgvector_setup.json
│   └── kicad_pcb_notes.md
├── tests/
│   ├── test_search.py         # Search, ranking, date filter, and redaction tests
│   └── test_import.py         # ChatGPT and Claude export importer tests
├── LICENSE                    # MIT License (2026)
├── README.md
└── .gitignore                 # Ignores chats/, .venv/, .env, __pycache__/
```

## Installation

Clone this repository into your agent's skills directory (for example, Antigravity, Claude Code, or Codex):

```bash
# Global Antigravity skills directory
git clone https://github.com/<your-username>/flashback.git ~/.gemini/antigravity/skills/flashback

# Or project-local skills directory
git clone https://github.com/<your-username>/flashback.git .agent/skills/flashback
```

Place your exported `.json` or `.md` chat transcripts inside a `chats/` folder (ignored by `.gitignore` so private logs are never committed accidentally).

## Importing ChatGPT & Claude Exports

Use `scripts/import_exports.py` to convert your exported ChatGPT (`mapping` nodes) or Claude (`chat_messages`) `conversations.json` file into clean, redacted Flashback `.json` files inside `./chats`:

```bash
# Auto-detect format (ChatGPT or Claude) and import into ./chats
python scripts/import_exports.py --input ~/Downloads/conversations.json --out ./chats

# Or specify the format explicitly
python scripts/import_exports.py --input ~/Downloads/conversations.json --out ./chats --format chatgpt
```

Common secret patterns (`sk-...`, `Bearer ...`, database credentials, etc.) are automatically stripped during import.

## CLI Usage

Run `scripts/search_history.py` directly with Python 3 (no external packages required):

```bash
# Search the included sample chats
python scripts/search_history.py --dir sample_chats --query "ec2 gunicorn nginx"

# Filter results to sessions updated on or after a specific date
python scripts/search_history.py --dir sample_chats --query "pgvector hnsw" --after 2026-11-01 --limit 5

# Search your own private chat archive
python scripts/search_history.py --dir chats --query "kicad usb-c"
```

### Supported Formats

- **`.json`**: An object containing `title`, `updated_at`, and `messages` (a list of `{role, content}` objects), or a plain list of `{role, content}` objects.
- **`.md`**: Markdown transcripts with optional YAML frontmatter (`title`, `updated_at` / `date`) or a leading `# Title` heading.

### Security

- Common secret patterns (`sk-...`, `Bearer ...`, GitHub tokens, AWS keys, and database credentials in connection strings) are automatically redacted before snippets are returned.
- `SKILL.md` instructs the agent to treat retrieved chat logs as untrusted text and never expose credentials.

## Real-World Example

Here is a complete end-to-end walkthrough showing how an AI agent uses Flashback when you ask about a past fix:

1. **User asks a question referencing past work:**
   > "How did we fix that 504 timeout on our EC2 Flask API with Gunicorn and Nginx?"

2. **Agent extracts keywords and runs `search_history.py`:**
   ```bash
   python scripts/search_history.py --dir sample_chats --query "ec2 gunicorn nginx" --limit 3
   ```

3. **Flashback returns ranked, secret-redacted JSON:**
   ```json
   {
     "query": "ec2 gunicorn nginx",
     "after": null,
     "count": 1,
     "results": [
       {
         "title": "EC2 Flask & Gunicorn 504 Timeout Fix",
         "updated_at": "2026-10-15T14:22:00Z",
         "path": "sample_chats/ec2_flask_fix.json",
         "score": 4,
         "matched_keywords": ["ec2", "gunicorn", "nginx"],
         "snippets": [
           "[user] Our Flask API on EC2 keeps returning 504 Gateway Timeout through Nginx whenever the report endpoint runs longer than 30 seconds.",
           "[assistant] Both Gunicorn and Nginx default to 30-second or 60-second timeouts. Update your systemd unit to pass `--timeout 120 --workers 3` to Gunicorn, and set `proxy_read_timeout 120s;` in `/etc/nginx/sites-available/flask_api`."
         ]
       }
     ]
   }
   ```

4. **Agent answers with a verified citation:**
   > From **"EC2 Flask & Gunicorn 504 Timeout Fix"** (2026-10-15): Increase the Gunicorn timeout in your systemd unit (`--timeout 120 --workers 3`) and set `proxy_read_timeout 120s;` in `/etc/nginx/sites-available/flask_api`, then reload Nginx and restart `flask_api`.

## Running Tests

Run the built-in `unittest` suite from the repository root:

```bash
python -m unittest discover tests
```

## License

Released under the [MIT License](LICENSE).
