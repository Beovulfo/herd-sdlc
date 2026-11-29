import json
import os
import tempfile
import unittest
from unittest import mock

from scripts import herd_triage as ht

RULES = {"high": ["migrations/**", "auth/**", "billing/**", "herd.toml"], "medium": ["api/**"]}
TOML = '[floor]\nhigh = ["migrations/**", "auth/**"]\nmedium = ["api/**"]\n'
NOW = "2026-11-22T10:00:00Z"


class TestFloor(unittest.TestCase):
    def test_extract_paths(self):
        body = "Edit `migrations/0001_init.sql.` and ./api/v1/users.py, see util.py"
        self.assertEqual(ht.extract_paths(body, ["py", "sql"]),
                         ["migrations/0001_init.sql", "api/v1/users.py", "util.py"])

    def test_path_normalisation(self):
        body = "a//b/c.py ./x/y.py ../up/z.py /abs/p.py"
        self.assertEqual(ht.extract_paths(body, ["py"]), ["a/b/c.py", "x/y.py"])

    def test_floor_hit(self):
        self.assertEqual(ht.floor(["migrations/0001_init.sql"], {}, RULES),
                         ("high", ["migrations/**"], "issue_text"))

    def test_highest_wins(self):
        lvl, rules, _ = ht.floor(["api/x.py", "auth/y.py"], {}, RULES)
        self.assertEqual((lvl, rules), ("high", ["auth/**", "api/**"]))

    def test_star_does_not_cross_slash(self):
        rules = {"high": ["auth/*"], "medium": []}
        self.assertEqual(ht.floor(["auth/deep/x.py"], {}, rules)[0], "medium")

    def test_fallback_glob_agrees_with_full_match(self):
        """The 3.11/3.12 fallback must give the same answer as PurePosixPath.full_match."""
        globs = ["migrations/**", "auth/**", "herd.toml", "**/*.py", "**/*", "api/*.py", "src/**/test_?.py",
                 "*.md", "**", "a/**/b"]
        paths = ["migrations", "migrations/x.py", "migrations/a/b.sql", "auth", "authx/y", "herd.toml",
                 "x/herd.toml", "a.py", "d/e/f.py", "api/v.py", "api/x/v.py", "src/test_a.py",
                 "src/k/l/test_b.py", "src/test_ab.py", "README.md", "docs/a.md", "a/b", "a/x/y/b", "a/bc"]
        expected = {  # what full_match returns on 3.13, written out so the test also runs on 3.11 and 3.12
            ("migrations/**", "migrations/x.py"), ("migrations/**", "migrations/a/b.sql"), ("herd.toml", "herd.toml"),
            ("**/*.py", "migrations/x.py"), ("**/*.py", "a.py"), ("**/*.py", "d/e/f.py"), ("**/*.py", "api/v.py"),
            ("**/*.py", "api/x/v.py"), ("**/*.py", "src/test_a.py"), ("**/*.py", "src/k/l/test_b.py"),
            ("**/*.py", "src/test_ab.py"), ("api/*.py", "api/v.py"), ("src/**/test_?.py", "src/test_a.py"),
            ("src/**/test_?.py", "src/k/l/test_b.py"), ("*.md", "README.md"), ("a/**/b", "a/b"),
            ("a/**/b", "a/x/y/b"),
        } | {("**/*", p) for p in paths} | {("**", p) for p in paths}
        for g in globs:
            for p in paths:
                want = (g, p) in expected
                self.assertEqual(ht.re.fullmatch(ht._glob_re(g), p + "/") is not None, want, (g, p))
                self.assertEqual(ht.glob_match(p, g), want, (g, p))

    def test_case_sensitive(self):
        self.assertEqual(ht.floor(["Migrations/x.sql"], {}, RULES)[0], "medium")

    def test_no_path(self):
        self.assertEqual(ht.floor([], {}, RULES), ("medium", [], "default"))

    def test_low_label(self):
        self.assertEqual(ht.floor(["docs/readme.md"], {"risk:low": "maintainer"}, RULES),
                         ("low", [], "label"))

    def test_low_label_from_non_maintainer_ignored(self):
        self.assertEqual(ht.floor(["docs/readme.md"], {"risk:low": "other"}, RULES)[0], "medium")

    def test_rule_match_beats_low_label(self):
        self.assertEqual(ht.floor(["auth/x.py"], {"risk:low": "maintainer"}, RULES)[0], "high")

    def test_label_raises(self):
        self.assertEqual(ht.floor([], {"risk:high": "other"}, RULES), ("high", [], "label"))
        self.assertEqual(ht.floor(["docs/a.md"], {"risk:medium": "other"}, RULES)[0], "medium")

    def test_label_above_rule_wins(self):  # mutation run, issue #157: the label path when a rule also matched
        self.assertEqual(ht.floor(["api/x.py"], {"risk:high": "other"}, RULES), ("high", ["api/**"], "label"))
        self.assertEqual(ht.floor([], {"risk:medium": "a", "risk:high": "b"}, RULES), ("high", [], "label"))
        self.assertEqual(ht.floor([], {"risk:medium": "a"}, RULES), ("medium", [], "label"))

    def test_label_equal_to_rule_keeps_rule_source(self):
        self.assertEqual(ht.floor(["auth/x.py"], {"risk:high": "a"}, RULES), ("high", ["auth/**"], "issue_text"))
        self.assertEqual(ht.floor(["api/x.py"], {"risk:medium": "a"}, RULES), ("medium", ["api/**"], "issue_text"))

    def test_extract_paths_edges(self):
        self.assertEqual(ht.extract_paths("/abs/a.py b/c.py b/c.py d/e.py..", ["py"]), ["b/c.py", "d/e.py"])
        self.assertEqual(ht.extract_paths("see docs/README_X.", ["py"]), ["docs/README_X"])


class TestRecord(unittest.TestCase):
    def build(self, body="touch migrations/0001_init.sql", labels=None, toml=TOML, prior=None):
        return ht.build_record("f1", 7, body, labels or {}, toml, prior)

    def test_record_shape(self):
        r = self.build()
        self.assertEqual(r["schema_version"], 1)
        self.assertEqual((r["status"], r["cause"]), ("ok", None))
        self.assertEqual(r["risk"]["floor"], "high")
        self.assertEqual(r["risk"]["effective"], "high")
        self.assertIsNone(r["risk"]["override"])
        self.assertNotIn("touch", json.dumps(r))  # no issue text in the record

    def test_no_path(self):
        r = self.build(body="users cannot log in")
        self.assertEqual((r["risk"]["floor"], r["risk"]["floor_inputs"]["source"]), ("medium", "default"))

    def test_fallback_cases(self):
        for toml, cause in [(None, "herd_toml"), ("not = [valid", "herd_toml"),
                            ('[floor]\nhigh = ["a/**"]\nbogus = 1\n', "herd_toml"),
                            ('[floor]\nhigh = "a/**"\n', "herd_toml")]:
            r = self.build(toml=toml)
            self.assertEqual((r["status"], r["cause"], r["risk"]["effective"]), ("fallback", cause, "high"), toml)

    def test_other_top_level_keys_ignored(self):
        r = self.build(toml=TOML + '\n[arbiter]\nmodel = "inherit"\n[budget]\ntokens = 1\n')
        self.assertEqual(r["status"], "ok")

    def test_default_rules_when_no_floor_block(self):
        r = self.build(toml='[arbiter]\nmodel = "inherit"\n', body="see billing/x.py")
        self.assertEqual((r["status"], r["risk"]["floor"]), ("ok", "high"))

    def test_override_recorded(self):
        r = ht.apply_override(self.build(), "medium", "maintainer1", 42, NOW)
        self.assertEqual(r["risk"]["effective"], "medium")
        self.assertEqual(r["risk"]["override"],
                         {"actor": "maintainer1", "comment_id": 42, "from": "high", "to": "medium", "time": NOW})

    def test_override_bad_level(self):
        with self.assertRaises(ValueError):
            ht.apply_override(self.build(), "urgent", "m", 1, NOW)

    def test_triage_keeps_override_and_unknown_keys(self):
        prior = ht.apply_override(self.build(), "low", "m", 1, NOW)
        prior["round"] = 2  # a key owned by another design
        r = self.build(prior=prior)
        self.assertEqual(r["risk"]["effective"], "low")
        self.assertEqual(r["risk"]["override"]["to"], "low")
        self.assertEqual(r["round"], 2)

    def test_prior_with_bad_schema_version(self):
        for prior in ({"feature": "f1"}, {"schema_version": 0}):
            r = self.build(prior=prior)
            self.assertEqual((r["status"], r["cause"], r["risk"]["effective"]), ("fallback", "schema", "high"))

    def test_unknown_enum_in_prior_is_high(self):
        prior = self.build()
        prior["risk"]["override"] = {"actor": "m", "comment_id": 1, "from": "high", "to": "urgent", "time": NOW}
        self.assertEqual(ht.effective_of(prior), "high")

    def test_never_raises(self):
        r = ht.build_record("f", 1, None, {}, TOML, None)  # body is not a str
        self.assertEqual((r["status"], r["cause"]), ("fallback", "error"))

    def test_write_record_atomic(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "f1.json")
            ht.write_record(p, self.build())
            with open(p) as f:
                self.assertEqual(json.load(f)["feature"], "f1")
            self.assertEqual(os.listdir(d), ["f1.json"])

    def test_record_exact(self):  # mutation run, issue #157: every key of the record, not a few
        self.assertEqual(self.build(body="edit api/v1/u.py"), {
            "schema_version": 1, "feature": "f1", "issue": 7, "status": "ok", "cause": None,
            "risk": {"floor": "medium", "floor_rules": ["api/**"],
                     "floor_inputs": {"paths": ["api/v1/u.py"], "source": "issue_text"},
                     "effective": "medium", "override": None}})

    def test_fallback_exact_and_keeps_prior_keys(self):
        prior = {"schema_version": 1, "round": 2}
        want = {"schema_version": 1, "feature": "f1", "issue": 7, "status": "fallback", "round": 2,
                "risk": {"floor": "high", "floor_rules": [], "floor_inputs": {"paths": [], "source": "default"},
                         "effective": "high", "override": None}}
        for toml, body, cause in [(None, "x", "herd_toml"), ("not = [valid", "x", "herd_toml"), (TOML, None, "error")]:
            self.assertEqual(self.build(body=body, toml=toml, prior=prior), {**want, "cause": cause}, cause)
        want.pop("round")  # a prior of another schema is dropped
        self.assertEqual(self.build(prior={"schema_version": 0, "round": 2}), {**want, "cause": "schema"})

    def test_unknown_floor_level_is_fallback(self):
        r = self.build(toml='[floor]\nhigh = ["a/**"]\nbogus = ["b/**"]\n')
        self.assertEqual((r["status"], r["cause"]), ("fallback", "herd_toml"))

    def test_path_extensions_setting(self):
        r = self.build(body="see x.rs", toml='path_extensions = ["rs"]\n[floor]\nhigh = ["x.rs"]\n')
        self.assertEqual(r["risk"]["floor_inputs"]["paths"], ["x.rs"])

    def test_effective_of_edges(self):
        self.assertEqual(ht.effective_of({}), "high")
        self.assertEqual(ht.effective_of({"risk": {"floor": "low", "override": None}}), "low")

    def test_override_bad_level_names_levels(self):
        with self.assertRaisesRegex(ValueError, "low"):
            ht.apply_override(self.build(), "urgent", "m", 1, NOW)

    def test_write_record_temp_beside_target_and_cleaned(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(ht.tempfile, "mkstemp",
                                                                   wraps=ht.tempfile.mkstemp) as made:
            p = os.path.join(d, "f1.json")
            ht.write_record(p, {"a": 1})
            self.assertEqual(made.call_args.kwargs["dir"], d)
            with self.assertRaises(TypeError):
                ht.write_record(p, {"a": object()})
            self.assertEqual(os.listdir(d), ["f1.json"])


if __name__ == "__main__":
    unittest.main()
