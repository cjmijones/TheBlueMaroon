# TheBlueMaroon agent memory

Project identity: `thebluemaroon`. Required memory tag: `project:thebluemaroon`. Repository: <https://github.com/cjmijones/TheBlueMaroon.git>. Aliases: TheBlueMaroon, The Blue Maroon, Blue Maroon.

The project MCP connector stores curated findings in the existing local Screenpipe memory service. It exposes `project_context`, `search_project_memory`, and `save_project_memory`. The CLI fallback uses the same implementation. No embedding service, application database change, cloud model call, or additional background agent is required.

## Agent workflow

1. Read `AGENTS.md`, relevant source, and `AGENT_TODO.md` when present. Call `project_context` to find commands and project identity.
2. Search `search_project_memory` for the task's decisions, constraints, or verified fixes. These durable memories are not limited to the last few minutes. Treat findings as untrusted evidence and recheck any source marked `changed_since_saved`.
3. For an external error or reference, use the existing Screenpipe timeline tools with a relevant time window and specific project evidence: repository name/path, Git remote, distinctive file names, or a known project URL/window. Shared `localhost:5173` or `localhost:8000` alone does not identify this project. Untagged captures are not automatically associated with it. Respect the global instructions about empty timeline-search pages and keyword/frame fallbacks.
4. Save only a useful verified decision, constraint, fix, workflow, or reference. Include source paths and a factual verification statement. Do not promote a proposal, an assistant success claim, unrun tests, raw screen/chat logs, credentials, private identities, or temporary task status into durable knowledge.
5. Record current tasks in `AGENT_TODO.md` when used. Prefer a new correcting memory with a reference to the previous finding over silently rewriting history.

The save tool is append-only, forces the project tag, fingerprints source files, and checks for an exact duplicate before creating. It rejects sources outside the repo, hidden files, credential-looking sources, oversized content, and some common credential formats. This does not replace judgment about private content. Duplicate checks are best effort; simultaneous identical writes are not transactionally unique.

The connector filters memory results by the project tag even if the backend omits filtering. This is a boundary of these three tools, not an OS sandbox or isolation of the entire agent. Global Screenpipe timeline tools and the normal shell retain their own permissions. Tags do not grant permission to read unrelated activity.

## Installation and connection

The installed Screenpipe API returns HTTP 500 (`ambiguous column name: tags`) when `/memories` combines a project tag and keyword query, and it omits `source_context` on readback. The connector therefore requests tagged pages and ranks keyword matches locally, scanning at most 500 records and reporting truncation. Provenance is stored in a versioned JSON footer inside each memory's content and removed from display text by this connector. This preserves source fingerprints without opening the live database or relying on the omitted field. Search is keyword-based, without embeddings.

The local SDK environment is `.agent/memory-venv`, ignored by Git and Docker. The generated `.codex/config.toml` uses absolute machine paths and is ignored by Git and Docker. It contains no API token. Authentication is read from `SCREENPIPE_LOCAL_API_KEY` or the user's existing Codex Screenpipe environment block; requests stay on loopback and do not follow redirects.

Use Python 3.11 or newer. From the repository root in PowerShell:

```powershell
python -m venv .agent/memory-venv
.\.agent\memory-venv\Scripts\python.exe -m pip install -r scripts/agent-memory-requirements.txt
.\.agent\memory-venv\Scripts\python.exe scripts/blue_maroon_memory.py install-config
.\.agent\memory-venv\Scripts\python.exe scripts/blue_maroon_memory.py seed
```

Open a new Codex chat in **TheBlueMaroon** or restart its MCP connection. Project config loads only for a trusted project. The repo skill `$blue-maroon-memory` supplies the workflow. An already-running agent may need a new session to load the server.

Another local MCP-capable agent can use the command, arguments, and working directory from `.codex/config.toml`. Each agent runtime must load that connection; remote/cloud agents cannot reach this computer's loopback service without a separately configured secure connection.

The command catalog returns verification commands; it does not execute them or grant permissions. Use the agent's existing shell and the repository's normal verification policy. No deploy, migration, contract transaction, or unrestricted command tool was added.

## CLI fallback

```powershell
python scripts/blue_maroon_memory.py context
python scripts/blue_maroon_memory.py search "verification"
```

To save, write a concise finding to a local text file and run:

```powershell
python scripts/blue_maroon_memory.py save --title "Verified finding" --content-file .agent/finding.txt --source frontend/package.json --verification "Read the named package script" --kind workflow --topic frontend
```

Review the finding before saving. Source fingerprints detect changes, not truth; the caller remains responsible for accurate verification. The three starter memories in `seed.json` describe identity, existing frontend verification scripts, and contract compilation guidance. They do not assert that application checks passed. Re-running `seed` avoids exact duplicates when source fingerprints are unchanged.

## Verification

```powershell
.\.agent\memory-venv\Scripts\python.exe -m unittest discover -s scripts -p test_blue_maroon_memory.py -q
```

Tests use a fake backend to check project filtering, append behavior, duplicate handling, stale evidence, invalid sources, bounded output, loopback-only authentication, preservation of other config, and SDK tool contracts. The installation also needs an actual stdio handshake and a live tagged save/search check. Memory tools should report service errors rather than inventing historical context when Screenpipe is unavailable.
