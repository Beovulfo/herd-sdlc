"""0.24.11: `herd note --open` says which criterion the limit leaves partly unmet (`--limits C1`, or `--limits none`),
and `herd done` refuses while an open note limits a human criterion (rule open-limits-human). In the 0.24.10 smoke,
herd-173's agent logged that printf with a redirect still counted as real evidence, against its human criterion C1,
and Herd said done."""
import json
import tempfile
import unittest
from unittest import mock

from scripts import herd
from tests.test_note_closes import Repo, notes_file


class Cli(Repo):
    def test_open_needs_limits(self):
        self.assertIn("--open needs --limits", self.refused("note", "--open", "a limit"))

    def test_limits_names_a_criterion_or_none(self):
        self.assertIn("no such criterion", self.refused("note", "--open", "--limits", "C9", "x"))
        self.assertIn("--limits goes with --open", self.refused("note", "--found", "--limits", "C1", "x"))
        self.ok("note", "--open", "--limits", "C1", "x")
        self.ok("note", "--open", "--limits", "NONE", "y")
        notes = [json.loads(line) for line in notes_file(self.root).read_text().splitlines()]
        self.assertEqual([n["limits"] for n in notes], ["C1", "none"])


EV = {"results": [{"id": "C1", "status": "passing", "text": "x", "source": "human"},
                  {"id": "C2", "status": "passing", "text": "y", "source": "agent-proposed"}], "route": "quick"}


class Rule(unittest.TestCase):
    def problems(self, notes):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(herd, "load_evidence", return_value=EV), \
                mock.patch.object(herd, "_stale", return_value=False), \
                mock.patch.object(herd, "load_notes", return_value=notes), \
                mock.patch.object(herd, "added_tests_failing", return_value=[]):
            return herd.problems(tmp, "t")

    def test_an_open_note_on_a_human_criterion_refuses(self):
        lines = self.problems([{"kind": "open", "text": "printf >&2 still counts", "limits": "C1"}])
        self.assertEqual(len(lines), 1)
        self.assertIn("open #1 says C1 is not fully met", lines[0])

    def test_closed_none_or_agent_criterion_does_not(self):
        self.assertEqual(self.problems([{"kind": "open", "text": "a", "limits": "C1"},
                                        {"kind": "fixed", "text": "b", "closes": 1}]), [])
        self.assertEqual(self.problems([{"kind": "open", "text": "a", "limits": "none"},
                                        {"kind": "open", "text": "b", "limits": "C2"},
                                        {"kind": "open", "text": "older note, no field"}]), [])

    def test_the_rule_is_listed(self):
        self.assertIn("open-limits-human", [r[0] for r in herd.RULES])
