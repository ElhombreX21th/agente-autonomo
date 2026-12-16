import os
import tempfile
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

from agent_v3.career_mobile import create_app, status, ledger_path
from agent_v3.browser_workflow import BrowserWorkflow
from pathlib import Path


class MobileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {
            "CAREER_MOBILE_TOKEN": "x" * 40,
            "CAREER_MOBILE_HOST": "",
            "CAREER_OUTPUT_DIR": self.temp.name,
            "CAREER_QUEUE_REPO": "owner/private",
            "CAREER_ALLOWED_HOSTS": "example.com",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(create_app(), base_url="http://127.0.0.1:8790")
        self.headers = {"Authorization": "Bearer " + "x" * 40}
        self.workflow = BrowserWorkflow.model_validate({
            "name": "Read-only test", "allowed_hosts": ["example.com"],
            "steps": [{"action": "goto", "value": "https://example.com"}, {"action": "inspect"}],
        })

    def test_mobile_authentication(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/jobs/1/status").status_code, 401)
        self.assertEqual(self.client.get("/api/jobs/1/status", headers=self.headers).json()["status"], "pending")
        self.assertEqual(self.client.get("/api/jobs/1/status", headers={**self.headers, "Origin": "https://evil.example"}).status_code, 403)

    @patch("agent_v3.career_mobile.fetch_workflow")
    def test_changed_plan_refused(self, fetch):
        fetch.return_value = ({"title": "[career-agent] test"}, self.workflow)
        reply = self.client.post("/api/jobs/1/execute", headers=self.headers, json={"digest": "0" * 64})
        self.assertEqual(reply.status_code, 409)
        self.assertEqual(status(1)["status"], "pending")

    @patch("agent_v3.career_mobile.fetch_workflow")
    def test_reserved_issue_never_runs_again(self, fetch):
        fetch.return_value = ({"title": "[career-agent] test"}, self.workflow)
        record = ledger_path("owner/private", Path(self.temp.name), 1)
        record.parent.mkdir(parents=True)
        record.write_text('{"status":"started"}')
        reply = self.client.post("/api/jobs/1/execute", headers=self.headers, json={"digest": self.workflow.digest()})
        self.assertEqual(reply.status_code, 409)

    @patch("agent_v3.career_mobile.fetch_workflow")
    def test_preview_contains_exact_steps(self, fetch):
        fetch.return_value = ({"title": "[career-agent] test"}, self.workflow)
        reply = self.client.get("/api/jobs/1/preview", headers=self.headers)
        self.assertEqual(reply.status_code, 200)
        self.assertEqual(reply.json()["plan"]["digest"], self.workflow.digest())
        self.assertEqual(len(reply.json()["ordered_steps"]), 2)

if __name__ == "__main__":
    unittest.main()
