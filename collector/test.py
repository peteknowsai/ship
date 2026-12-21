#!/usr/bin/env python3
"""The collector against a fake GitHub. No network, no real approvals."""
import copy
import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import collector as c

HEAD, BASE, NEW, MERGED = "a" * 40, "b" * 40, "c" * 40, "d" * 40


def run_of(name, conclusion="SUCCESS", app="cloudflare-workers-and-pages", status="COMPLETED"):
    return {"name": name, "status": status, "conclusion": conclusion, "checkSuite": {"app": {"slug": app}}}


GUARD = run_of("GitGuardian Security Checks", app="gitguardian")


def pr(head=HEAD, runs=None, state="SUCCESS", **over):
    data = {"number": 7, "state": "OPEN", "isDraft": False, "baseRefName": "main", "baseRefOid": BASE,
            "headRefName": "feat/x", "headRefOid": head, "headRepository": {"nameWithOwner": c.REPO},
            "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": None,
            "autoMergeRequest": None,
            "labels": {"nodes": [{"name": c.READY}], "pageInfo": {"hasNextPage": False}},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": state, "contexts": {
                "pageInfo": {"hasNextPage": False}, "nodes": runs or [GUARD, run_of(c.CI)]}}}}]}}
    data.update(over)
    return data


class Fake:
    def __init__(self, *reads, files=("homezero/app.ts",), behind=0, commit=None):
        self.reads, self.files, self.behind, self.commit, self.writes = list(reads), files, behind, commit, []

    def queued(self):
        return [7]

    def read(self, number):
        return copy.deepcopy(self.reads.pop(0) if len(self.reads) > 1 else self.reads[0])

    def api(self, path, data=None, method=None):
        if method:
            self.writes.append((method, path, data))
            return {"merged": True, "sha": MERGED}
        if "/files" in path:
            return [f if isinstance(f, dict) else {"filename": f} for f in self.files]
        if path.startswith("/commits/"):
            return self.commit
        if path.endswith("...main?per_page=1"):
            return {"status": "ahead"}
        return {"status": "diverged" if self.behind else "ahead", "behind_by": self.behind}


def github_merge(parents=(HEAD, BASE), login="web-flow", verified=True):
    return {"parents": [{"sha": p} for p in parents], "committer": {"login": login},
            "commit": {"verification": {"verified": verified}}}


class Collector(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.told = []
        for target, value in (("ROOT", self.home / "state"), ("notify", self.told.append),
                              ("fast_forward", lambda: None), ("reconcile", lambda: []),
                              ("advise", mock.Mock(side_effect=AssertionError("asked the model")))):
            patch = mock.patch.object(c, target, value)
            patch.start()
            self.addCleanup(patch.stop)

    def approved(self, head=HEAD, hours=0, **more):
        when = c.now() - dt.timedelta(hours=hours)
        c.save(c.receipt(7), {"head": head, "time": when.isoformat(), **more})

    def test_merges_only_the_approved_commit(self):
        self.approved()
        git = Fake(pr())
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
        self.assertEqual(git.writes, [("PUT", "/pulls/7/merge", {"sha": HEAD, "merge_method": "squash"})])
        self.assertFalse(c.receipt(7).exists())

    def test_dry_run_writes_nothing(self):
        self.approved()
        for behind, status in ((0, "would merge"), (2, "updating from main")):
            git = Fake(pr(), behind=behind)
            self.assertEqual(c.process(git, 7, False), status)
            self.assertEqual(git.writes, [])

    def test_refusals(self):
        label = lambda *names: {"nodes": [{"name": n} for n in names], "pageInfo": {"hasNextPage": False}}
        cases = {
            "draft or closed": pr(isDraft=True),
            "wrong repository or branch": pr(baseRefName="release"),
            "head changed since approval": pr(head=NEW),
            "another merge is scheduled": pr(autoMergeRequest={"enabledAt": "x"}),
            "queue label missing or blocked": pr(labels=label(c.READY, "hold")),
            "review required": pr(reviewDecision="CHANGES_REQUESTED"),
            "needs rebase": pr(mergeable="CONFLICTING"),
            "checks pending": pr(state="PENDING"),
            "check not green": pr(runs=[GUARD, run_of(c.CI, "SKIPPED")]),
            c.NO_CI: pr(runs=[GUARD]),
            "merge blocked or pending": pr(mergeStateStatus="UNSTABLE"),
        }
        for reason, data in cases.items():
            with self.subTest(reason):
                self.approved()
                git = Fake(data)
                self.assertEqual(c.process(git, 7, True), reason)
                self.assertEqual(git.writes, [])

    def test_a_label_alone_is_not_approval(self):
        git = Fake(pr())
        self.assertEqual(c.process(git, 7, True), "missing local approval")
        self.assertEqual(git.writes, [])

    def test_ci_from_another_app_does_not_count(self):
        self.approved()
        self.assertEqual(c.process(Fake(pr(runs=[GUARD, run_of(c.CI, app="someone-else")])), 7, True), c.NO_CI)

    def test_failed_ci_asks_the_model_once_and_never_merges(self):
        self.approved()
        c.advise.side_effect = None
        c.advise.return_value = "Investigate"
        git = Fake(pr(state="FAILURE", runs=[GUARD, run_of(c.CI, "FAILURE")]))
        for _ in range(2):
            self.assertEqual(c.process(git, 7, True), "remote CI failure. Advisory only: Investigate")
        c.advise.assert_called_once_with(
            {"checks": 2, "failed": 1, "cancelled": 0, "timed_out": 0, "build_failed": True})
        self.assertEqual(git.writes, [])

    def test_docs_only_needs_no_site_build(self):
        self.approved()
        docs = pr(runs=[GUARD])
        self.assertTrue(c.process(Fake(docs, files=["AGENTS.md", "homezero/docs/a.html"]), 7, True).startswith("merged"))
        for files in (["AGENTS.md", ".github/workflows/promote.yml"], [],
                      [{"filename": "a.md", "previous_filename": "homezero/app.ts"}], ["a.md"] * 100):
            self.approved()
            self.assertEqual(c.process(Fake(docs, files=files), 7, True), c.NO_CI)

    def test_docs_only_still_refuses_a_failing_check(self):
        self.approved()
        red = pr(state="FAILURE", runs=[run_of("GitGuardian Security Checks", "FAILURE", "gitguardian")])
        with mock.patch.object(c, "triage", return_value="x"):
            self.assertIn("remote CI failure", c.process(Fake(red, files=["a.md"]), 7, True))

    def test_behind_main_updates_then_merges_without_asking_again(self):
        self.approved()
        git = Fake(pr(), behind=1)
        self.assertEqual(c.process(git, 7, True), "updating from main")
        self.assertEqual(git.writes, [("PUT", "/pulls/7/update-branch", {"expected_head_sha": HEAD})])
        git = Fake(pr(head=NEW), commit=github_merge())
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
        self.assertEqual(git.writes[0][2]["sha"], NEW)

    def test_any_other_new_commit_needs_fresh_approval(self):
        for commit in (github_merge(login="peteknowsai"), github_merge(verified=False),
                       github_merge(parents=(NEW, BASE)), github_merge(parents=(HEAD,))):
            self.approved(updating=True)
            git = Fake(pr(head=NEW), commit=commit)
            self.assertEqual(c.process(git, 7, True), "head changed since approval")
            self.assertEqual(git.writes, [])
        self.approved()  # no update was asked for
        self.assertEqual(c.process(Fake(pr(head=NEW), commit=github_merge()), 7, True), "head changed since approval")

    def test_state_moving_mid_check_stops_the_merge(self):
        for second in (pr(baseRefOid=NEW), pr(head=NEW), pr(state="PENDING")):
            self.approved()
            git = Fake(pr(), second)
            self.assertEqual(c.process(git, 7, True), "state changed during checks")
            self.assertEqual(git.writes, [])

    def test_waiting_too_long_is_reported(self):
        self.approved(hours=3)
        self.assertEqual(c.process(Fake(pr(state="PENDING")), 7, True), "stuck: checks pending")

    def test_problems_are_told_once_and_only_when_they_last(self):
        self.approved()
        git = Fake(pr(mergeable="CONFLICTING"))
        for expected in (0, 1, 1):
            c.run(lambda: git)
            self.assertEqual(len(self.told), expected)
        git.reads = [pr(state="PENDING")]
        c.run(lambda: git)
        c.run(lambda: git)
        self.assertEqual(self.told, ["HomeZero PR 7: needs rebase"])

    def test_an_outage_is_recorded(self):
        def down():
            raise OSError
        c.run(down)
        c.run(down)
        self.assertEqual(self.told, ["HomeZero queue unavailable (OSError)"])

    def test_queue_and_hold(self):
        c.approve(Fake(pr()), 7, HEAD)
        self.assertEqual(json.loads(c.receipt(7).read_text())["head"], HEAD)
        c.hold(7)
        self.assertFalse(c.receipt(7).exists())
        with self.assertRaises(ValueError):
            c.approve(Fake(pr(head=NEW)), 7, HEAD)
        self.assertFalse(c.receipt(7).exists())


class Reconcile(unittest.TestCase):
    def test_reports_leftovers_and_removes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            repo, trees = home / "Projects/demo", home / ".t3/worktrees/demo"

            def git(*args, at=repo):
                subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(at), *args],
                               check=True, capture_output=True)
            repo.mkdir(parents=True)
            git("init", "-b", "main")
            git("commit", "--allow-empty", "-m", "first")
            for name in ("landed", "dirty", "unmerged"):
                git("worktree", "add", "-b", name, str(trees / name))
            (trees / "dirty/note").write_text("unsaved")
            (trees / "unmerged/new").write_text("work")
            git("add", ".", at=trees / "unmerged")
            git("commit", "-m", "work", at=trees / "unmerged")
            (trees / "stray").mkdir()
            with mock.patch.object(c.Path, "home", return_value=home):
                found = c.reconcile()
            self.assertEqual(len(found), 2, found)
            self.assertTrue(any("possibly integrated" in f and f.endswith("/landed") for f in found))
            self.assertTrue(any(f.startswith("Unmatched") and f.endswith("/stray") for f in found))
            self.assertEqual({p.name for p in trees.iterdir()}, {"landed", "dirty", "unmerged", "stray"})


if __name__ == "__main__":
    unittest.main()
