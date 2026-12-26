import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.agents import SupportTeam
from app.meko_adapter import MekoAdapter, MirroringMemory
from app.memory import SharedMemory


class MemoryWriteSearchTest(unittest.TestCase):
    def test_write_and_get(self):
        m = SharedMemory()
        rec = m.write(key="fix:a", value="Restart the gateway", agent="resolver",
                      source="agent_inference", confidence=0.8)
        self.assertEqual(rec.version, 1)
        self.assertEqual(m.get("fix:a").value, "Restart the gateway")
        self.assertIsNone(m.get("fix:missing"))

    def test_search_ranks_relevant_first_and_skips_superseded(self):
        m = SharedMemory()
        m.write(key="fix:vpn", value="VPN idle timeout: raise gateway timeout",
                agent="resolver", source="runbook", confidence=0.9)
        m.write(key="fix:printer", value="Restart the print spooler",
                agent="resolver", source="runbook", confidence=0.9)
        hits = m.search("vpn timeout")
        self.assertEqual(hits[0]["key"], "fix:vpn")
        self.assertTrue(all(h["status"] != "superseded" for h in hits))

    def test_validation(self):
        m = SharedMemory()
        with self.assertRaises(ValueError):
            m.write(key="", value="x", agent="a", source="runbook", confidence=0.5)
        with self.assertRaises(ValueError):
            m.write(key="k", value="x", agent="a", source="runbook", confidence=1.5)
        with self.assertRaises(ValueError):
            m.write(key="k", value="x", agent="a", source="rumor", confidence=0.5)


class ConflictTest(unittest.TestCase):
    def test_verified_beats_unverified(self):
        m = SharedMemory()
        m.write(key="fix:vpn", value="Reinstall everything", agent="intake",
                source="unverified_report", confidence=0.6)
        winner = m.write(key="fix:vpn", value="Raise idle timeout to 1800s",
                         agent="auditor", source="verified_outcome", confidence=0.95)
        self.assertEqual(winner.status, "active")
        self.assertEqual(m.get("fix:vpn").value, "Raise idle timeout to 1800s")
        history = m.history("fix:vpn")
        self.assertEqual([h["status"] for h in history], ["superseded", "active"])
        self.assertEqual(len(m.snapshot()["conflicts"]), 1)
        self.assertFalse(m.snapshot()["conflicts"][0]["contested"])

    def test_close_scores_are_contested_not_silently_dropped(self):
        m = SharedMemory()
        m.write(key="fix:x", value="Do A", agent="resolver",
                source="agent_inference", confidence=0.80)
        m.write(key="fix:x", value="Do B", agent="intake",
                source="agent_inference", confidence=0.82)
        statuses = [h["status"] for h in m.history("fix:x")]
        self.assertEqual(statuses, ["contested", "contested"])
        self.assertTrue(m.snapshot()["conflicts"][0]["contested"])

    def test_corroboration_supersedes_quietly(self):
        m = SharedMemory()
        m.write(key="fix:x", value="Do A", agent="resolver",
                source="agent_inference", confidence=0.7)
        m.write(key="fix:x", value="Do A", agent="auditor",
                source="verified_outcome", confidence=0.95)
        self.assertEqual(m.snapshot()["conflicts"], [])
        self.assertEqual(m.get("fix:x").version, 2)


class MultiAgentSharingTest(unittest.TestCase):
    def test_second_ticket_reuses_first_agents_fix(self):
        team = SupportTeam()
        first = team.handle({"id": "T-1", "symptom_id": "password-loop",
                             "symptom": "SSO login loops"})
        second = team.handle({"id": "T-2", "symptom_id": "password-loop",
                              "symptom": "SSO loop again"})
        self.assertFalse(first["reused"])
        self.assertTrue(second["reused"])
        self.assertLess(second["steps"], first["steps"])
        agents_in_trace = {t["agent"] for t in second["trace"]}
        self.assertEqual(agents_in_trace, {"intake", "resolver", "auditor"})
        # Decision traces are themselves shared memories.
        self.assertIsNotNone(team.memory.get("decision:T-2"))

    def test_untrusted_seed_is_challenged_and_replaced(self):
        team = SupportTeam()
        team.seed_conflict_demo()
        result = team.handle({"id": "T-1", "symptom_id": "vpn-timeout",
                              "symptom": "VPN drops when idle"})
        self.assertFalse(result["reused"])  # unverified fix not trusted
        best = team.memory.get("fix:vpn-timeout")
        self.assertIn("1800s", best.value)
        self.assertGreaterEqual(team.memory.snapshot()["stats"]["conflicts"], 1)


class FakeMeko(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeMeko.calls.append((self.path, self.headers.get("Authorization"), body))
        payload = json.dumps({"results": [{"id": "m1"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class MekoAdapterTest(unittest.TestCase):
    def setUp(self):
        FakeMeko.calls = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeMeko)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()

    def test_adapter_posts_documented_routes_with_bearer_token(self):
        adapter = MekoAdapter(self.base, "dp-123", "test-token")
        adapter.add_memory(text="[fix:a] Restart it", agent_id="resolver",
                           metadata={"key": "fix:a", "version": 1})
        adapter.search(query="restart", agent_id="intake")
        self.assertEqual(FakeMeko.calls[0][0], "/api/v1/datapacks/dp-123/memories")
        self.assertEqual(FakeMeko.calls[0][1], "Bearer test-token")
        self.assertEqual(FakeMeko.calls[0][2]["agent_id"], "resolver")
        self.assertEqual(FakeMeko.calls[1][0], "/api/v1/datapacks/dp-123/search")

    def test_mirroring_reports_failure_instead_of_faking_success(self):
        adapter = MekoAdapter("http://127.0.0.1:1", "dp", "t", timeout=0.2)
        memory = MirroringMemory(SharedMemory(), adapter)
        record = memory.write(key="fix:a", value="Restart it", agent="resolver",
                              source="runbook", confidence=0.9)
        self.assertEqual(record.status, "active")  # local write still succeeds
        self.assertFalse(memory.mirror_log[0]["mirrored"])
        self.assertIn("error", memory.mirror_log[0])

    def test_from_env_requires_all_three_settings(self):
        import os
        for var in ("MEKO_BASE_URL", "MEKO_DATAPACK_ID", "MEKO_TOKEN"):
            os.environ.pop(var, None)
        self.assertIsNone(MekoAdapter.from_env())


if __name__ == "__main__":
    unittest.main()
