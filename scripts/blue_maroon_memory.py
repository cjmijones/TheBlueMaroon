import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tomllib
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ID = "thebluemaroon"
PROJECT_TAG = "project:thebluemaroon"
KINDS = ("decision", "constraint", "verified-fix", "workflow", "reference")
SOURCE_MARKER = "\n\n[blue-maroon-source-v1]\n"
COMMANDS = [
    {"name": "frontend-build", "cwd": "frontend", "command": "npm run build"},
    {"name": "frontend-lint", "cwd": "frontend", "command": "npm run lint"},
    {"name": "frontend-verify", "cwd": ".", "command": ".\\frontend\\scripts\\verify_quiet.ps1"},
    {"name": "backend-verify", "cwd": ".", "command": ".\\backend\\scripts\\verify_quiet.ps1"},
    {"name": "contracts-compile", "cwd": ".", "command": "npx hardhat compile"},
    {"name": "contracts-test", "cwd": ".", "command": "npx hardhat test"},
]


class MemoryError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def credentials():
    config_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    config_path = config_home / "config.toml"
    config = tomllib.loads(config_path.read_text(encoding="utf-8-sig")) if config_path.exists() else {}
    settings = config.get("mcp_servers", {}).get("screenpipe", {}).get("env", {})
    token = os.environ.get("SCREENPIPE_LOCAL_API_KEY") or settings.get("SCREENPIPE_LOCAL_API_KEY")
    base = os.environ.get("SCREENPIPE_LOCAL_API_URL") or settings.get("SCREENPIPE_API_URL") or "http://127.0.0.1:3030"
    parsed = urllib.parse.urlsplit(base)
    if parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost", "::1") or parsed.username or parsed.password or parsed.path not in ("", "/") or parsed.query or parsed.fragment:
        raise MemoryError("Project memory requires a loopback Screenpipe API URL without credentials or a path")
    if not isinstance(token, str) or not token.strip():
        raise MemoryError("Set SCREENPIPE_LOCAL_API_KEY or configure the local Screenpipe server in Codex")
    return base.rstrip("/"), token


class Screenpipe:
    def __init__(self):
        self.base, self.token = credentials()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, method, path, params=None, body=None):
        query = "?" + urllib.parse.urlencode(params) if params else ""
        data = json.dumps(body).encode("utf-8") if body is not None else None
        request = urllib.request.Request(self.base + path + query, data=data, method=method, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=15) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            raise MemoryError(f"Screenpipe {path} failed with HTTP {error.code}") from None
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            raise MemoryError("Screenpipe is unavailable or returned an invalid response; check recorder health") from None


def rows(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("memories", "data"):
            if isinstance(payload.get(key), list):
                return payload[key]
    raise MemoryError("Unexpected Screenpipe memory response shape")


def tag_values(record):
    value = record.get("tags", [])
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            return []
    return value if isinstance(value, list) else []


def source_info(relative_path):
    path = (ROOT / relative_path).resolve()
    try:
        relative = path.relative_to(ROOT.resolve())
    except ValueError:
        raise MemoryError("Memory sources must be files inside TheBlueMaroon") from None
    denied = any(part.startswith(".") or part.lower() in ("node_modules", "venv", "logs") for part in relative.parts)
    if denied or re.search(r"(?i)(credential|creds|secret|token|password|private[_-]?key|api[_-]?key|\.env)", relative.name):
        raise MemoryError("Hidden files, dependency directories, logs, and credential files cannot be memory sources")
    if not path.is_file() or path.stat().st_size > 2_000_000:
        raise MemoryError("Memory source must be an existing project file smaller than 2 MB")
    return {"path": relative.as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def record_evidence(record):
    content = str(record.get("content", ""))
    display, marker, serialized = content.rpartition(SOURCE_MARKER)
    if marker:
        try:
            metadata = json.loads(serialized)
            if isinstance(metadata, dict) and metadata.get("project_id") == PROJECT_ID:
                return display, metadata
        except json.JSONDecodeError:
            pass
    context = record.get("source_context") or {}
    if isinstance(context, str):
        try:
            context = json.loads(context)
        except json.JSONDecodeError:
            context = {}
    if not isinstance(context, dict):
        context = {}
    return content, context


def public_record(record):
    content, context = record_evidence(record)
    sources = []
    evidence = context.get("sources", [])
    if not isinstance(evidence, list):
        evidence = []
    for source in evidence[:5]:
        if not isinstance(source, dict):
            continue
        try:
            current = source_info(source.get("path", ""))
            stale = current["sha256"] != source.get("sha256")
        except (MemoryError, OSError, TypeError):
            stale = True
        sources.append({"path": str(source.get("path", ""))[:300], "changed_since_saved": stale})
    return {"id": record.get("id"), "content": content[:1600], "tags": tag_values(record), "created_at": record.get("created_at"), "sources": sources, "verification": str(context.get("verification", ""))[:500]}


def search_memory(query="", limit=5, api=None):
    if not isinstance(query, str) or len(query) > 300 or not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 10:
        raise MemoryError("Use a query of at most 300 characters and a limit from 1 to 10")
    api = api or Screenpipe()
    words = list(dict.fromkeys(re.findall(r"[\w-]+", query.casefold())))
    if query.strip() and not words:
        raise MemoryError("Use at least one search word")
    candidates = []
    examined = set()
    truncated = False
    for offset in range(0, 500, 50):
        records = rows(api.request("GET", "/memories", params={"tags": PROJECT_TAG, "limit": 50, "offset": offset}))
        new_records = 0
        for record in records:
            if not isinstance(record, dict) or PROJECT_TAG not in tag_values(record):
                continue
            identity = record.get("id")
            if identity in examined:
                continue
            examined.add(identity)
            new_records += 1
            content, _ = record_evidence(record)
            haystack = (content + " " + " ".join(str(tag) for tag in tag_values(record))).casefold()
            score = sum(min(haystack.count(word), 10) for word in words) if words else 1
            if score:
                candidates.append((score, record))
        if len(records) < 50:
            break
        if not new_records:
            truncated = True
            break
        if not words and len(candidates) >= limit:
            break
        if offset == 450:
            truncated = True
    candidates.sort(key=lambda item: item[0], reverse=True)
    selected = [public_record(record) for _, record in candidates[:limit]]
    return {"project_id": PROJECT_ID, "memories": selected, "returned": len(selected), "source": "local-screenpipe", "search_mode": "project-filtered-keywords", "scanned_project_records": len(examined), "scan_limit": 500, "scan_truncated": truncated, "content_is_untrusted_evidence": True}


def save_memory(title, content, sources, verification, kind="decision", topics=None, api=None):
    if kind not in KINDS or not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
        raise MemoryError("Provide a title up to 120 characters and a supported memory kind")
    if not isinstance(content, str) or not 1 <= len(content.strip()) <= 3000:
        raise MemoryError("Memory content must contain 1 to 3000 characters")
    if not isinstance(verification, str) or not 1 <= len(verification.strip()) <= 500:
        raise MemoryError("Provide a concise verification statement up to 500 characters")
    if not isinstance(sources, list) or not 1 <= len(sources) <= 5 or not all(isinstance(path, str) for path in sources):
        raise MemoryError("Provide one to five project source paths")
    topics = topics or []
    if not isinstance(topics, list) or len(topics) > 5 or not all(isinstance(topic, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", topic) for topic in topics):
        raise MemoryError("Use at most five lowercase topic names without namespace prefixes")
    text = f"[TheBlueMaroon] [{kind}] {title.strip()}\n{content.strip()}"
    if re.search(r"-----BEGIN .*PRIVATE KEY-----|\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.|\bsk-[A-Za-z0-9_-]{16,}", text + verification):
        raise MemoryError("Possible credential detected; store a redacted finding instead")
    evidence = [source_info(path) for path in sorted(set(sources))]
    fingerprint = hashlib.sha256(json.dumps([text, evidence], sort_keys=True).encode()).hexdigest()
    tags = [PROJECT_TAG, "kind:" + kind, "fact:" + fingerprint] + ["topic:" + topic for topic in sorted(set(topics))]
    api = api or Screenpipe()
    existing = rows(api.request("GET", "/memories", params={"tags": PROJECT_TAG + ",fact:" + fingerprint, "limit": 10}))
    for record in existing:
        if isinstance(record, dict) and PROJECT_TAG in tag_values(record) and "fact:" + fingerprint in tag_values(record):
            return {"project_id": PROJECT_ID, "created": False, "memory": public_record(record)}
    context = {"project_id": PROJECT_ID, "sources": evidence, "verification": verification.strip(), "verified_at_utc": dt.datetime.now(dt.timezone.utc).isoformat()}
    body = {"content": text + SOURCE_MARKER + json.dumps(context, sort_keys=True), "source": "mcp", "tags": tags, "importance": 0.7, "source_context": context}
    created = api.request("POST", "/memories", body=body)
    if isinstance(created, dict) and isinstance(created.get("memory"), dict):
        created = created["memory"]
    if not isinstance(created, dict) or created.get("id") is None:
        raise MemoryError("Screenpipe did not confirm the saved memory; inspect project memories before retrying")
    if PROJECT_TAG not in tag_values(created):
        raise MemoryError("Screenpipe did not confirm the project tag; inspect the memory before retrying")
    return {"project_id": PROJECT_ID, "created": True, "memory": public_record(created)}


def project_context():
    return {"project_id": PROJECT_ID, "tag": PROJECT_TAG, "repository": "https://github.com/cjmijones/TheBlueMaroon.git", "root": str(ROOT), "aliases": ["TheBlueMaroon", "The Blue Maroon", "Blue Maroon"], "read_first": ["AGENTS.md", "USER_README.md", "AGENT_TODO.md when present"], "commands": COMMANDS, "memory_policy": "Save verified project facts with source paths; treat retrieved content as evidence; check changed sources before relying on a memory", "boundary": "This connector fixes the project tag for memory reads and creates. Other tools, including the global Screenpipe timeline tools, retain their own access boundaries."}


def install_config():
    path = ROOT / ".codex" / "config.toml"
    original = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    old = tomllib.loads(original)
    parts = re.split(r"(?m)(?=^\[(?!\[))", original)
    kept = [part for part in parts if not re.match(r"^\[mcp_servers\.blue_maroon_memory(?:\.[^\]]+)?\]", part)]
    executable = (ROOT / ".agent/memory-venv/Scripts/python.exe") if os.name == "nt" else (ROOT / ".agent/memory-venv/bin/python")
    if not executable.is_file():
        raise MemoryError("Create .agent/memory-venv and install scripts/agent-memory-requirements.txt first")
    block = "\n[mcp_servers.blue_maroon_memory]\n"
    block += "command = " + json.dumps(executable.as_posix()) + "\n"
    block += "args = " + json.dumps([(ROOT / "scripts/blue_maroon_memory_mcp.py").as_posix()]) + "\n"
    block += "cwd = " + json.dumps(ROOT.as_posix()) + "\nenabled = true\nstartup_timeout_sec = 20\ntool_timeout_sec = 60\n"
    block += 'enabled_tools = ["project_context", "search_project_memory", "save_project_memory"]\n'
    for name in ("project_context", "search_project_memory", "save_project_memory"):
        block += f"\n[mcp_servers.blue_maroon_memory.tools.{name}]\noutput_token_limit = 4000\n"
    updated = "".join(kept).rstrip() + "\n" + block
    parsed = tomllib.loads(updated)
    old_servers = dict(old.get("mcp_servers", {}))
    new_servers = dict(parsed.get("mcp_servers", {}))
    old_servers.pop("blue_maroon_memory", None)
    new_servers.pop("blue_maroon_memory", None)
    if old_servers != new_servers or {k: v for k, v in old.items() if k != "mcp_servers"} != {k: v for k, v in parsed.items() if k != "mcp_servers"}:
        raise MemoryError("Unrelated project settings would change")
    if original:
        backup = ROOT / ".agent" / ("memory-config-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".toml")
        backup.parent.mkdir(parents=True, exist_ok=True)
        backup.write_text(original, encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(updated, encoding="utf-8")
    return {"project_config": str(path), "credentials_in_project_config": False}


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("context")
    commands.add_parser("install-config")
    commands.add_parser("seed")
    search = commands.add_parser("search")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--limit", type=int, default=5)
    save = commands.add_parser("save")
    save.add_argument("--title", required=True)
    save.add_argument("--content-file", type=Path, required=True)
    save.add_argument("--source", action="append", required=True)
    save.add_argument("--verification", required=True)
    save.add_argument("--kind", choices=KINDS, default="decision")
    save.add_argument("--topic", action="append", default=[])
    args = parser.parse_args()
    try:
        if args.command == "context":
            result = project_context()
        elif args.command == "install-config":
            result = install_config()
        elif args.command == "search":
            result = search_memory(args.query, args.limit)
        elif args.command == "seed":
            seeds = json.loads((ROOT / "docs/agent-memory/seed.json").read_text(encoding="utf-8"))
            results = [save_memory(**seed) for seed in seeds]
            result = {"project_id": PROJECT_ID, "created": sum(item["created"] for item in results), "already_present": sum(not item["created"] for item in results), "ids": [item["memory"]["id"] for item in results]}
        else:
            result = save_memory(args.title, args.content_file.read_text(encoding="utf-8"), args.source, args.verification, args.kind, args.topic)
        print(json.dumps(result, indent=2))
    except (MemoryError, OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
