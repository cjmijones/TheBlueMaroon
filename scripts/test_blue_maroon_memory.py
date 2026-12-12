import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import blue_maroon_memory as memory


class FakeScreenpipe:
    def __init__(self):
        self.records = []
        self.calls = []

    def request(self, method, path, params=None, body=None):
        self.calls.append((method, path, params, body))
        if method == "GET":
            offset = (params or {}).get("offset", 0)
            limit = (params or {}).get("limit", 50)
            return {"memories": self.records[offset:offset+limit]}
        result = dict(body, id=len(self.records) + 1)
        result.pop("source_context", None)
        self.records.append(result)
        return result


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "guide.md").write_text("verified source", encoding="utf-8")
        self.root_patch = patch.object(memory, "ROOT", self.root)
        self.root_patch.start()
        self.api = FakeScreenpipe()

    def tearDown(self):
        self.root_patch.stop()
        self.temp.cleanup()

    def save(self, **changes):
        args = dict(title="Verified fact", content="Use the project wrapper", sources=["guide.md"], verification="Read the source", topics=["verification"], api=self.api)
        args.update(changes)
        return memory.save_memory(**args)

    def test_filters_foreign_records_even_if_backend_ignores_tags(self):
        self.api.records = [{"id": 1, "content": "foreign fact", "tags": ["project:other"]}, {"id": 2, "content": "local fact", "tags": [memory.PROJECT_TAG]}]
        result = memory.search_memory("fact", api=self.api)
        self.assertEqual([item["id"] for item in result["memories"]], [2])
        self.assertEqual(self.api.calls[0][2]["tags"], memory.PROJECT_TAG)

    def test_save_forces_project_and_records_source_fingerprint(self):
        result = self.save()
        self.assertTrue(result["created"])
        record = self.api.records[0]
        self.assertIn(memory.PROJECT_TAG, record["tags"])
        self.assertNotIn("source_context", record)
        self.assertEqual(result["memory"]["sources"][0]["path"], "guide.md")
        self.assertFalse(result["memory"]["sources"][0]["changed_since_saved"])
        self.assertEqual([call[0] for call in self.api.calls], ["GET", "POST"])

    def test_repeat_save_does_not_create_duplicate(self):
        first = self.save()
        second = self.save()
        self.assertFalse(second["created"])
        self.assertEqual(first["memory"]["id"], second["memory"]["id"])
        self.assertEqual(len(self.api.records), 1)

    def test_source_change_marks_old_memory_stale(self):
        self.save()
        (self.root / "guide.md").write_text("updated source", encoding="utf-8")
        self.assertTrue(memory.search_memory(api=self.api)["memories"][0]["sources"][0]["changed_since_saved"])

    def test_rejects_path_escape_and_sensitive_sources(self):
        (self.root / "oidc_login_xyz_creds.txt").write_text("private fixture", encoding="utf-8")
        for path in ("../outside.md", ".env", "oidc_login_xyz_creds.txt", "secrets.json"):
            with self.subTest(path=path), self.assertRaises(memory.MemoryError):
                self.save(sources=[path])
        self.assertFalse(self.api.calls)

    def test_malformed_evidence_does_not_break_retrieval(self):
        self.api.records = [{"id": 1, "content": "local", "tags": [memory.PROJECT_TAG], "source_context": {"sources": None}}]
        self.assertEqual(memory.search_memory(api=self.api)["memories"][0]["sources"], [])

    def test_rejects_foreign_topic_and_missing_evidence(self):
        for changes in ({"topics": ["project:other"]}, {"sources": []}, {"verification": ""}, {"kind": "delete"}):
            with self.subTest(changes=changes), self.assertRaises(memory.MemoryError):
                self.save(**changes)
        self.assertFalse(self.api.calls)

    def test_rejects_secret_shaped_content(self):
        with self.assertRaises(memory.MemoryError):
            self.save(content="-----BEGIN PRIVATE KEY-----")
        self.assertFalse(self.api.calls)

    def test_search_bounds_output(self):
        with self.assertRaises(memory.MemoryError):
            memory.search_memory("x", 100, api=self.api)
        self.api.records = [{"id": 1, "content": "x" * 8000, "tags": [memory.PROJECT_TAG]}]
        self.assertEqual(len(memory.search_memory(api=self.api)["memories"][0]["content"]), 1600)

    def test_credentials_refuse_nonlocal_destination(self):
        with patch.dict("os.environ", {"SCREENPIPE_LOCAL_API_KEY": "private-test-key", "SCREENPIPE_LOCAL_API_URL": "https://example.com"}):
            with self.assertRaises(memory.MemoryError):
                memory.credentials()

    def test_keyword_search_pages_without_broken_backend_query(self):
        self.api.records = [{"id": i, "content": "unrelated", "tags": [memory.PROJECT_TAG]} for i in range(75)]
        self.api.records[-1]["content"] = "distinctive verified workflow"
        result = memory.search_memory("distinctive", api=self.api)
        self.assertEqual(result["returned"], 1)
        self.assertEqual(result["memories"][0]["id"], 74)
        self.assertEqual(len(self.api.calls), 2)
        self.assertTrue(all("q" not in call[2] for call in self.api.calls))

    def test_redirects_are_not_followed(self):
        self.assertIsNone(memory.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com"))

    def test_config_preserves_other_settings_and_contains_no_key(self):
        path = self.root / ".codex" / "config.toml"
        path.parent.mkdir()
        path.write_text('[mcp_servers.existing]\ncommand = "existing"\n', encoding="utf-8")
        executable = self.root / (".agent/memory-venv/Scripts/python.exe" if memory.os.name == "nt" else ".agent/memory-venv/bin/python")
        executable.parent.mkdir(parents=True)
        executable.touch()
        memory.install_config()
        memory.install_config()
        config = memory.tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(config["mcp_servers"]["existing"]["command"], "existing")
        self.assertEqual(set(config["mcp_servers"]), {"existing", "blue_maroon_memory"})
        self.assertNotIn("SCREENPIPE_LOCAL_API_KEY", path.read_text(encoding="utf-8"))


class ProtocolTests(unittest.TestCase):
    def test_sdk_tool_contracts_and_project_write(self):
        from mcp import Client
        from blue_maroon_memory_mcp import server

        async def check():
            api = FakeScreenpipe()
            with patch.object(memory, "Screenpipe", return_value=api):
                async with Client(server) as client:
                    tools = {tool.name: tool for tool in (await client.list_tools()).tools}
                    self.assertEqual(set(tools), {"project_context", "search_project_memory", "save_project_memory"})
                    self.assertTrue(tools["search_project_memory"].annotations.read_only_hint)
                    self.assertFalse(tools["save_project_memory"].annotations.read_only_hint)
                    self.assertNotIn("project_id", tools["save_project_memory"].input_schema["properties"])
                    self.assertFalse((await client.call_tool("project_context", {})).is_error)
                    result = await client.call_tool("save_project_memory", {"title": "Protocol test", "content": "Test data only", "sources": ["AGENTS.md"], "verification": "Test fixture source read"})
                    self.assertFalse(result.is_error)
                    self.assertIn(memory.PROJECT_TAG, api.records[0]["tags"])
                    found = await client.call_tool("search_project_memory", {"query": "Protocol"})
                    self.assertFalse(found.is_error)
                    self.assertIn("Protocol test", json.dumps(found.structured_content))
        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
