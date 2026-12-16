import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from agent_v3.browser_workflow import BrowserStep, BrowserWorkflow, write_runner_request
from agent_v3.career_bridge import parse_workflow, require_private_repo, reserve_issue


class CareerBridgeTests(unittest.TestCase):
    def payload(self, steps=None):
        return json.dumps({
            "name": "Synthetic career form",
            "allowed_hosts": ["example.com"],
            "steps": [{"action": "goto", "value": "https://example.com/jobs"}]
            + (steps if steps is not None else [{"action": "inspect"}]),
        })

    def test_inspect_is_read_only(self):
        workflow = parse_workflow(self.payload(), {"example.com"})
        self.assertFalse(workflow.preview()["approval_required"])

    def test_upload_needs_exact_approval_and_basename(self):
        workflow = parse_workflow(self.payload([
            {"action": "upload", "selector": "#resume", "value": "sample.pdf"}
        ]), {"example.com"})
        self.assertTrue(workflow.preview()["approval_required"])
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermissionError):
                write_runner_request(workflow, Path(tmp) / "request.json")
        for path in ["../secret.pdf", "/tmp/secret.pdf", "C:\\secret.pdf", "secret.txt"]:
            with self.assertRaises(ValidationError):
                BrowserStep(action="upload", selector="#resume", value=path)

    def test_reject_unapproved_host_and_arbitrary_env(self):
        with self.assertRaises(ValueError):
            parse_workflow(self.payload(), {"different.example"})
        with self.assertRaises(ValueError):
            parse_workflow(self.payload([
                {"action": "fill", "selector": "#email", "secret_env": "GITHUB_TOKEN"}
            ]), {"example.com"})

    def test_approved_profile_field(self):
        workflow = parse_workflow(self.payload([
            {"action": "fill", "selector": "#email", "secret_env": "CAREER_EMAIL"}
        ]), {"example.com"})
        self.assertEqual(workflow.preview()["write_actions"][0]["value"], "[secret]")

    def test_reject_public_queue(self):
        with patch("agent_v3.career_bridge.gh", return_value='{"visibility":"PUBLIC"}'):
            with self.assertRaises(ValueError):
                require_private_repo("owner/public-repo")

    def test_reserve_issue_once_even_if_digest_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            reserve_issue(Path(tmp), "owner/private", 7, "a" * 64)
            with self.assertRaises(FileExistsError):
                reserve_issue(Path(tmp), "owner/private", 7, "b" * 64)


if __name__ == "__main__":
    unittest.main()
