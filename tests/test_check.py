import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import qadvice  # noqa: E402
import qcheck  # noqa: E402


def row(fault, seed=1, **kw):
    r = dict(fault=fault, seed=seed, rc=0, secs=10, out="x", valid=True, completed=100, faults_injected=2,
             lost=0, dup_complete=0, dup_unexplained=0, concurrent=0, redelivered=0)
    r.update(kw)
    return r


class ArgTests(unittest.TestCase):
    def test_defaults(self):
        a = qcheck.parse_args(["celery", "--app", "proj.celery:app"])
        self.assertEqual((a.broker, a.seeds, a.faults), ("redis", 3, ["kill", "term", "broker-restart"]))
        self.assertEqual(a.drain, 150.0)  # celery on redis: kombu's ~100 s unacked sweep
        b = qcheck.parse_args(["celery", "--app", "proj.celery:app", "--broker", "rabbitmq"])
        self.assertEqual(b.drain, 60.0)

    def test_kombu_570_advice(self):
        s = {"task_acks_late": True, "kombu": "5.7.0"}
        self.assertTrue(any("11054" in t for t in qadvice.advise("celery", "broker-restart", {"lost"}, s, "redis")))
        s["kombu"] = "5.6.2"
        self.assertFalse(any("11054" in t for t in qadvice.advise("celery", "broker-restart", {"lost"}, s, "redis")))

    def test_quick_means_one_seed(self):
        self.assertEqual(qcheck.parse_args(["celery", "--app", "a:b", "--quick"]).seeds, 1)

    def test_celery_needs_app(self):
        with self.assertRaises(SystemExit):
            qcheck.parse_args(["celery"])

    def test_rq_app_optional_and_flags(self):
        a = qcheck.parse_args(["rq", "--retry", "3", "--job-timeout", "30"])
        env = qcheck.run_env(a)
        self.assertEqual((env["QC_RQ_RETRY"], env["QC_RQ_JOB_TIMEOUT"]), ("3", "30"))
        self.assertNotIn("QC_APP", env)

    def test_rq_rejects_rabbitmq_and_celery_rejects_rq_flags(self):
        with self.assertRaises(SystemExit):
            qcheck.parse_args(["rq", "--broker", "rabbitmq"])
        with self.assertRaises(SystemExit):
            qcheck.parse_args(["celery", "--app", "a:b", "--retry", "2"])

    def test_bad_fault_and_bad_env(self):
        with self.assertRaises(SystemExit):
            qcheck.parse_args(["celery", "--app", "a:b", "--faults", "kill,nope"])
        with self.assertRaises(SystemExit):
            qcheck.parse_args(["celery", "--app", "a:b", "--env", "NOEQUALS"])

    def test_env_pairs_and_pre_import(self):
        a = qcheck.parse_args(["celery", "--app", "a:b", "--env", "X=1=2", "--pre-import", "django"])
        env = qcheck.run_env(a)
        self.assertEqual((env["X"], env["QC_PRE_IMPORT"], env["QC_APP"]), ("1=2", "django", "a:b"))


class AdviceTests(unittest.TestCase):
    def test_celery_lost_on_kill_without_acks_late(self):
        out = qadvice.advise("celery", "kill", {"lost"}, {"task_acks_late": False}, "redis")
        self.assertEqual(len(out), 1)
        self.assertIn("task_reject_on_worker_lost=True", out[0])

    def test_celery_lost_with_acks_late_is_redelivery_hint_only_on_redis(self):
        s = {"task_acks_late": True}
        self.assertIn("drain", qadvice.advise("celery", "kill", {"lost"}, s, "redis")[0])
        self.assertEqual(qadvice.advise("celery", "kill", {"lost"}, s, "rabbitmq"), [])

    def test_celery_lost_on_term_without_acks_late(self):
        out = qadvice.advise("celery", "term", {"lost"}, {"task_acks_late": False}, "redis")
        self.assertEqual(len(out), 1)
        self.assertIn("SIGTERM", out[0])
        self.assertEqual(qadvice.advise("celery", "term", {"lost"}, {"task_acks_late": True}, "redis"), [])

    def test_rq_has_no_unmeasured_advice(self):
        self.assertEqual(qadvice.advise("rq", "kill", {"lost"}, {"retry": 0}, "redis"), [])

    def test_no_rule_no_advice(self):
        self.assertEqual(qadvice.advise("celery", "pause", {"lost"}, {"task_acks_late": False}, "redis"), [])
        self.assertEqual(qadvice.advise("celery", "kill", set(), {"task_acks_late": False}, "redis"), [])

    def test_short_visibility_timeout_warning(self):
        s = {"task_acks_late": True, "visibility_timeout": 2}
        self.assertEqual(len(qadvice.config_warnings("celery", s, "redis")), 1)
        self.assertEqual(qadvice.config_warnings("celery", dict(s, visibility_timeout=10), "redis"), [])
        self.assertEqual(qadvice.config_warnings("celery", s, "rabbitmq"), [])


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.a = qcheck.parse_args(["celery", "--app", "a:b", "--quick"])
        self.s = {"task_acks_late": False}
        self.rows = [row("none"), row("kill", lost=4, redelivered=0), row("term", dup_complete=3),
                     row("broker-restart", valid=False, note="INVALID run")]
        self.rows[3].pop("lost")
        self.v = qcheck.summarize(self.a, self.s, self.rows)

    def test_verdicts(self):
        st = {v["fault"]: v["status"] for v in self.v}
        self.assertEqual(st, {"none": "ok", "kill": "ANOMALY", "term": "ok", "broker-restart": "INVALID"})
        kill = [v for v in self.v if v["fault"] == "kill"][0]
        self.assertEqual(kill["anomalies"], ["lost"])
        self.assertTrue(kill["advice"])

    def test_dup_complete_alone_passes(self):
        v = qcheck.summarize(self.a, self.s, [row("none"), row("term", dup_complete=9)])
        self.assertEqual(qcheck.exit_code(v), 0)

    def test_exit_codes(self):
        self.assertEqual(qcheck.exit_code(self.v), 1)
        only_invalid = [v for v in self.v if v["fault"] in ("none", "broker-restart")]
        self.assertEqual(qcheck.exit_code(only_invalid), 2)

    def test_table_and_markdown(self):
        self.assertIn("ANOMALY", qcheck.render_table(self.v))
        md = qcheck.render_markdown(self.a, self.s, self.v, [], 1)
        self.assertIn("| kill | 1 | ANOMALY | 4 |", md)
        self.assertIn("### Advice", md)

    def test_junit_parses(self):
        root = ET.fromstring(qcheck.render_junit(self.a, self.v, 42))
        self.assertEqual((root.get("tests"), root.get("failures"), root.get("errors")), ("4", "1", "1"))
        self.assertEqual(len(root.findall(".//failure")), 1)
        self.assertEqual(len(root.findall(".//error")), 1)

    def test_json_roundtrip(self):
        json.loads(json.dumps(dict(faults=self.v)))


class MainTests(unittest.TestCase):
    def test_main_writes_outputs_with_stubbed_runs(self):
        saved = (qcheck.probe, qcheck.one_run)
        qcheck.probe = lambda a, env: {"task_acks_late": True}
        qcheck.one_run = lambda a, env, fault, seed: row(fault, seed)
        try:
            with tempfile.TemporaryDirectory() as d:
                summary = os.path.join(d, "summary.md")
                os.environ["GITHUB_STEP_SUMMARY"] = summary
                code = qcheck.main(["celery", "--app", "a:b", "--quick", "--faults", "kill",
                                    "--json", os.path.join(d, "r.json"), "--junit", os.path.join(d, "r.xml")])
                self.assertEqual(code, 0)
                self.assertEqual(json.load(open(os.path.join(d, "r.json")))["exit_code"], 0)
                ET.parse(os.path.join(d, "r.xml"))
                with open(summary) as f:
                    self.assertIn("queue-chaos check", f.read())
        finally:
            os.environ.pop("GITHUB_STEP_SUMMARY", None)
            qcheck.probe, qcheck.one_run = saved


if __name__ == "__main__":
    unittest.main()
