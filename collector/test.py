#!/usr/bin/env python3
"""The collector against a fake GitHub. No network, no real queue."""
import copy
import datetime as dt
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import collector as c
import rules

HEAD, BASE, NEW, MERGED = "a" * 40, "b" * 40, "c" * 40, "d" * 40


def run_of(name, conclusion="SUCCESS", app="cloudflare-workers-and-pages", status="COMPLETED"):
    return {"name": name, "status": status, "conclusion": conclusion, "checkSuite": {"app": {"slug": app}}}


GUARD = run_of("GitGuardian Security Checks", app="gitguardian")


def reviews(*states):
    return {"nodes": [{"state": s} for s in states], "pageInfo": {"hasNextPage": False}}


def hours(n):
    return (c.now() + dt.timedelta(hours=n)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def label(*names):
    return {"nodes": [{"name": n} for n in names], "pageInfo": {"hasNextPage": False}}


def pr(head=HEAD, runs=None, state="SUCCESS", **over):
    data = {"number": 7, "state": "OPEN", "isDraft": False, "baseRefName": "main", "baseRefOid": BASE,
            "headRefName": "feat/x", "headRefOid": head, "headRepository": {"nameWithOwner": c.REPO},
            "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": None,
            "autoMergeRequest": None, "latestOpinionatedReviews": reviews(),
            "labels": {"nodes": [{"name": c.READY}], "pageInfo": {"hasNextPage": False}},
            "commits": {"nodes": [{"commit": {"oid": head, "statusCheckRollup": {"state": state, "contexts": {
                "pageInfo": {"hasNextPage": False}, "nodes": runs or [GUARD, run_of(c.CI)]}}}}]}}
    data.update(over)
    return data


def changed_file(name, lines=2, status="modified", patch="@@ -1 +1 @@\n-a\n+b", **over):
    return {"filename": name, "status": status, "additions": lines, "deletions": 0, "patch": patch, **over}


class Fake:
    """Answers only the exact calls the collector should make. Anything else is an error."""

    def __init__(self, *reads, files=("homezero/app.ts",), behind=0, parents=(HEAD, BASE), queue=(7,)):
        self.reads, self.changes, self.behind = list(reads), files, behind
        self.parents, self.queue, self.writes = parents, queue, []
        self.repo, self.private, self.posts, self.refuses = c.REPO, True, [], None

    def queued(self):
        return list(self.queue)

    def query(self, fields):
        assert fields == "isPrivate"
        return {"isPrivate": self.private}

    def files(self, number=7):
        return [f if isinstance(f, dict) else changed_file(f) for f in self.changes]

    def read(self, number):
        return copy.deepcopy(self.reads.pop(0) if len(self.reads) > 1 else self.reads[0])

    def api(self, path, data=None, method=None):
        if path.startswith("/issues/"):
            self.posts.append((method, path, data))
            if self.refuses:
                raise self.refuses
            return {"id": 99}
        if method is None:
            base, head = path.removeprefix("/compare/").removesuffix("?per_page=1").split("...")
            assert base in (BASE, NEW) and head in (HEAD, NEW), path
            return {"status": "diverged" if self.behind else "ahead", "behind_by": self.behind,
                    "files": self.files()}
        self.writes.append((method, path, data))
        if (method, path) == ("POST", "/merges"):
            assert data["base"] == "feat/x" and data["head"] == BASE, data
            return {"sha": NEW, "parents": [{"sha": p} for p in self.parents]}
        assert (method, path) == ("PUT", "/pulls/7/merge") and data["merge_method"] == "squash", path
        return {"merged": True, "sha": MERGED}


class Collector(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.told, self.delivers = [], True

        def notify(text):
            if self.delivers:
                self.told.append(text)
            return self.delivers
        for target, value in (("ROOT", self.home / "state"), ("notify", notify), ("reconcile", lambda: []),
                              ("T3_DB", self.home / "t3.sqlite"),
                              ("decide", mock.Mock(side_effect=AssertionError("asked the model"))),
                              ("advise", mock.Mock(side_effect=AssertionError("asked the model")))):
            patch = mock.patch.object(c, target, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.schedule(error=None)

    def schedule(self, error="Missed a scheduled run because the server was not running at that time.",
                 enabled=1, upcoming=23, updated=0):
        with sqlite3.connect(self.home / "t3.sqlite") as db:
            db.execute("drop table if exists scheduled_tasks")
            db.execute("create table scheduled_tasks (task_id, enabled, last_run_error, next_run_at, updated_at, thread_id)")
            db.execute("insert into scheduled_tasks values (?,?,?,?,?,?)",
                       (c.TRAIN, enabled, error, hours(upcoming) if enabled else None, hours(updated),
                        "thread:train"))
        db.close()

    def t3(self, active=-24, questions=0, run=None, fails=None):
        """T3's command line. `sent` holds the messages it took."""
        self.sent = []

        def command(*args):
            self.assertEqual(args[:2], (str(c.T3), "thread"))
            if args[2] == "show":
                return json.dumps({"thread": {"updatedAt": hours(active), "activeRunId": run,
                                              "pendingRequestCount": questions}})
            self.sent.append(args[2:])
            if fails:
                raise fails
        patch = mock.patch.object(c, "command", command)
        patch.start()
        self.addCleanup(patch.stop)

    def due(self, when=-1):
        c.save(c.ROOT / "release.json", {"next": hours(when)})

    def idle(self):
        return c.run(lambda: Fake(pr(), queue=()))

    def queued(self):
        c.save(c.receipt(7), {"head": HEAD, "time": c.now().isoformat()})

    def test_merges_only_the_queued_commit(self):
        self.queued()
        git = Fake(pr())
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
        self.assertEqual(git.writes, [("PUT", "/pulls/7/merge", {"sha": HEAD, "merge_method": "squash"})])
        self.assertFalse(c.receipt(7).exists())

    def test_dry_run_writes_nothing(self):
        self.queued()
        for behind, status in ((0, "would merge"), (2, "updating from main")):
            git = Fake(pr(), behind=behind)
            self.assertEqual(c.process(git, 7, False), status)
            self.assertEqual(git.writes, [])

    def test_refusals(self):
        cases = {
            "draft or closed": pr(isDraft=True),
            "wrong repository or branch": pr(baseRefName="release"),
            "head changed since it was queued": pr(head=NEW),
            "another merge is scheduled": pr(autoMergeRequest={"enabledAt": "x"}),
            "queue label missing or blocked": pr(labels=label(c.READY, "Hold")),
            "review required": pr(latestOpinionatedReviews=reviews("APPROVED", "CHANGES_REQUESTED")),
            "needs rebase": pr(mergeable="CONFLICTING"),
            "checks pending": pr(state="PENDING"),
            "check not green": pr(runs=[GUARD, run_of(c.CI, "SKIPPED")]),
            c.NO_CI: pr(runs=[GUARD]),
            "merge blocked or pending": pr(mergeStateStatus="UNSTABLE"),
        }
        for reason, data in cases.items():
            with self.subTest(reason):
                self.queued()
                git = Fake(data)
                self.assertEqual(c.process(git, 7, True), reason)
                self.assertEqual(git.writes, [])

    def test_a_label_alone_merges_nothing(self):
        git = Fake(pr())
        self.assertEqual(c.process(git, 7, True), "not queued here")
        self.assertEqual(git.writes, [])

    def test_ci_from_another_app_does_not_count(self):
        self.queued()
        self.assertEqual(c.process(Fake(pr(runs=[GUARD, run_of(c.CI, app="someone-else")])), 7, True), c.NO_CI)

    def test_failed_ci_asks_the_model_once_and_never_merges(self):
        self.queued()
        c.advise.side_effect = None
        c.advise.return_value = "Investigate"
        git = Fake(pr(state="FAILURE", runs=[GUARD, run_of(c.CI, "FAILURE")]))
        for _ in range(2):
            self.assertEqual(c.process(git, 7, True), "remote CI failure. Advisory only: Investigate")
        c.advise.assert_called_once_with(
            {"checks": 2, "failed": 1, "cancelled": 0, "timed_out": 0, "build_failed": True})
        self.assertEqual(git.writes, [])

    def test_paths_ci_never_builds_need_no_build(self):
        self.queued()
        docs = pr(runs=[GUARD])
        files = ["AGENTS.md", "homezero/docs/a.html", ".gitignore", ".claude/skills"]
        self.assertTrue(c.process(Fake(docs, files=files), 7, True).startswith("merged"))
        for files in (["AGENTS.md", ".github/workflows/promote.yml"], [".github/a.md"], [], ["homezero/mac/a.swift"],
                      [changed_file("a.md", previous_filename="homezero/app.ts")], ["a.md"] * 300):
            self.queued()
            self.assertEqual(c.process(Fake(docs, files=files), 7, True), c.NO_CI)

    def test_those_paths_still_refuse_a_failing_check(self):
        self.queued()
        red = pr(state="FAILURE", runs=[run_of("GitGuardian Security Checks", "FAILURE", "gitguardian")])
        with mock.patch.object(c, "triage", return_value="x"):
            self.assertIn("remote CI failure", c.process(Fake(red, files=["a.md"]), 7, True))

    def test_behind_main_updates_then_merges_without_asking_again(self):
        for state in ("CLEAN", "BEHIND"):
            self.queued()
            git = Fake(pr(mergeStateStatus=state), behind=1)
            self.assertEqual(c.process(git, 7, True), "updating from main")
            self.assertEqual([w[:2] for w in git.writes], [("POST", "/merges")])
            git = Fake(pr(head=NEW))
            self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
            self.assertEqual(git.writes[0][2]["sha"], NEW)

    def test_a_push_during_the_update_needs_queueing_again(self):
        self.queued()
        git = Fake(pr(), behind=1, parents=(MERGED, BASE))
        self.assertEqual(c.process(git, 7, True), "head changed since it was queued")
        self.assertEqual(json.loads(c.receipt(7).read_text())["head"], HEAD)
        self.assertEqual(c.process(Fake(pr(head=NEW)), 7, True), "head changed since it was queued")

    def test_a_failed_update_leaves_nothing_to_exploit(self):
        self.queued()
        git = Fake(pr(), behind=1)
        git.api = mock.Mock(side_effect=[git.api(f"/compare/{BASE}...{HEAD}?per_page=1"), OSError("409")])
        self.assertEqual(c.collect(git, True), {7: "check or merge failed"})
        self.assertEqual(c.process(Fake(pr(head=NEW)), 7, True), "head changed since it was queued")

    def test_leaving_the_queue_ends_the_receipt(self):
        self.queued()
        for gone in (pr(isDraft=True), {**pr(), "state": "CLOSED"}, pr(labels=label())):
            for reads, queue in (([gone], ()), ([gone], (7,)), ([pr(), gone], (7,))):
                self.queued()
                c.collect(Fake(*reads, queue=queue), False)
                self.assertTrue(c.receipt(7).exists())
                c.collect(Fake(*reads, queue=queue), True)
                self.assertEqual(c.collect(Fake(pr()), True), {7: "not queued here"})

    def test_a_lagging_list_does_not_end_a_receipt(self):
        self.queued()
        self.assertEqual(c.collect(Fake(pr(state="PENDING"), queue=()), True), {7: "checks pending"})
        self.assertTrue(c.receipt(7).exists())

    def test_one_merge_per_pass(self):
        self.queued()
        self.assertEqual(c.collect(Fake(pr(), queue=(7, 8)), True),
                         {7: "merged " + MERGED, 8: "waiting for the merge ahead"})

    def test_an_unanswered_merge_ends_the_pass(self):
        refused = urllib.error.HTTPError("", 405, "", {}, io.BytesIO())
        for error, first, second in ((OSError("timed out"), c.NO_ANSWER, "waiting for the merge ahead"),
                                     (refused, "check or merge failed", "head changed since it was queued")):
            self.queued()
            git = Fake(pr(), queue=(7, 8))
            diff = git.api(f"/compare/{BASE}...{HEAD}?per_page=1")
            git.api = mock.Mock(side_effect=[diff, error])
            c.save(c.receipt(8), {"head": MERGED})
            self.assertEqual(c.collect(git, True), {7: first, 8: second})

    def test_state_moving_mid_check_stops_the_merge(self):
        for second in (pr(baseRefOid=NEW), pr(head=NEW), pr(state="PENDING")):
            self.queued()
            git = Fake(pr(), second)
            self.assertEqual(c.process(git, 7, True), "state changed during checks")
            self.assertEqual(git.writes, [])

    def later(self, hours):
        clock = c.now() + dt.timedelta(hours=hours)
        patch = mock.patch.object(c, "now", lambda: clock)
        patch.start()
        self.addCleanup(patch.stop)

    def test_problems_are_told_once_and_only_when_they_last(self):
        self.queued()
        git = Fake(pr(mergeable="CONFLICTING"))
        for expected in (0, 1, 1):
            c.run(lambda: git)
            self.assertEqual(len(self.told), expected)
        c.enqueue(Fake(pr()), 7, HEAD)  # queued again, so the same problem is news again
        c.run(lambda: git)
        c.run(lambda: git)
        self.assertEqual(self.told, ["HomeZero PR 7: needs rebase"] * 2)

    def test_still_unmerged_after_two_hours_is_told_once(self):
        self.queued()
        waits = [pr(state="PENDING"), pr(runs=[GUARD]), pr(mergeStateStatus="UNSTABLE")]
        c.run(lambda: Fake(waits[0]))
        self.assertEqual(self.told, [])
        self.later(3)
        for data in waits[1:] + waits:  # the reason keeps changing
            c.run(lambda: Fake(data))
        self.assertEqual(self.told, ["HomeZero PR 7: stuck, " + c.NO_CI])

    def test_an_earlier_problem_does_not_hide_a_long_wait(self):
        self.queued()
        for _ in range(2):
            c.run(lambda: Fake(pr(mergeable="CONFLICTING")))
        self.later(3)
        for _ in range(2):
            c.run(lambda: Fake(pr(state="PENDING")))
        self.assertEqual(self.told, ["HomeZero PR 7: needs rebase", "HomeZero PR 7: stuck, checks pending"])

    def test_an_undelivered_notification_is_tried_again(self):
        self.queued()
        self.delivers = False
        with mock.patch.object(c, "reconcile", lambda: ["one"]):
            for _ in range(3):
                c.run(lambda: Fake(pr(mergeable="CONFLICTING")))
            self.delivers = True
            for _ in range(2):
                c.run(lambda: Fake(pr(mergeable="CONFLICTING")))
        self.assertEqual(self.told, ["HomeZero PR 7: needs rebase",
                                     "1 new leftover worktrees to look at. Ask Ship for status."])

    def test_an_outage_is_told_whatever_the_error(self):
        for error in (OSError, RuntimeError, OSError):
            c.run(mock.Mock(side_effect=error))
        self.assertEqual(self.told, ["HomeZero queue: unavailable"])

    def test_a_damaged_report_does_not_stop_merging(self):
        self.queued()
        (c.ROOT / "status.json").write_text("{")
        self.assertEqual(c.run(lambda: Fake(pr())), {"7": "merged " + MERGED})

    def test_queueing_says_when_the_collector_is_not_running(self):
        self.assertIn("NOT RUNNING", c.enqueue(Fake(pr()), 7, HEAD))
        c.run(lambda: Fake(pr(state="PENDING")))
        self.assertNotIn("NOT RUNNING", c.enqueue(Fake(pr()), 7, HEAD))
        self.later(2)
        self.assertIn("NOT RUNNING", c.enqueue(Fake(pr()), 7, HEAD))

    def test_a_missed_release_starts_once(self):
        self.t3()
        self.due()
        self.schedule(upcoming=-1)  # awake again, T3 hasn't noticed yet
        self.idle()
        self.assertEqual(self.sent, [])
        self.schedule()
        for _ in range(3):
            self.assertEqual(self.idle(), {})
        self.assertEqual(self.sent, [("send", "thread:train", c.CATCH_UP)])
        self.due()  # the next morning is missed too
        self.idle()
        self.assertEqual(len(self.sent), 2)

    def test_only_a_missed_release_starts(self):
        self.t3()
        for quiet in ({"error": None}, {"error": "Claude API rate limit reached."}, {"enabled": 0},
                      {"updated": -2}):  # an old miss, then an edit just before the run was due
            self.due()
            self.schedule(**quiet)
            self.idle()
        # T3 keeps the old "Missed". Editing, or pausing and starting again, is not a new miss.
        self.schedule(enabled=0)
        self.idle()
        for upcoming in (23, 22):
            self.schedule(upcoming=upcoming)
            self.idle()
        self.assertEqual(self.sent, [])

    def test_a_release_already_under_way_is_not_started_again(self):
        self.t3(active=-0.5, questions=1, run="run:7")
        self.due()
        self.schedule()
        self.assertEqual(self.idle(), {})
        self.assertEqual(self.sent, [])

    def test_a_missed_release_waits_for_github_and_for_a_merge_to_settle(self):
        self.t3()
        self.queued()
        self.due()
        self.schedule()
        c.run(mock.Mock(side_effect=OSError))
        c.run(lambda: Fake(pr()))
        self.assertEqual(self.sent, [])
        self.idle()
        self.assertEqual(len(self.sent), 1)

    def test_a_release_that_will_not_start_is_retried_and_reported(self):
        for broken in ({"questions": 1}, {"run": "run:7"}, {"fails": subprocess.CalledProcessError(1, "t3")},
                       {"fails": subprocess.TimeoutExpired("t3", 30)}):
            with self.subTest(broken):
                self.told.clear()
                (c.ROOT / "status.json").unlink(missing_ok=True)
                self.t3(**broken)
                self.due()
                self.schedule()
                for _ in range(3):
                    self.assertEqual(self.idle(), {"release": "catch-up failed"})
                self.assertEqual(self.told, ["HomeZero release: catch-up failed"])
                self.assertEqual(len(self.sent), 3 if "fails" in broken else 0)

    def test_queue_and_hold(self):
        c.enqueue(Fake(pr()), 7, HEAD)
        self.assertEqual(json.loads(c.receipt(7).read_text())["head"], HEAD)
        c.hold(7)
        self.assertFalse(c.receipt(7).exists())
        with self.assertRaises(ValueError):
            c.enqueue(Fake(pr(head=NEW)), 7, HEAD)
        self.assertFalse(c.receipt(7).exists())


    # The merge step. Off unless a test turns it on.
    def off(self):
        (c.ROOT / "settings.json").unlink(missing_ok=True)

    def on(self, *names):
        c.save(c.ROOT / "settings.json", {name: True for name in names or ("rules",)})

    def hub(self, git, repo=c.REPO):
        git.repo = repo
        patch = mock.patch.object(c, "GitHub", lambda repo=c.REPO: git)
        patch.start()
        self.addCleanup(patch.stop)
        return git

    SIGN_IN = "homezero/web/login.ts"
    BIG = changed_file("homezero/web/Map.tsx", 900)

    def test_with_the_rules_off_everything_merges_as_before(self):
        for files in ([self.SIGN_IN], [self.BIG]):
            self.queued()
            git = Fake(pr(), files=files)
            self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
            self.assertEqual(git.posts, [])

    def test_a_damaged_setting_merges_nothing(self):
        self.queued()
        (c.ROOT / "settings.json").write_text("{")
        git = Fake(pr())
        self.assertEqual(c.collect(git, True), {7: "check or merge failed"})
        self.assertEqual(git.writes, [])
        for damaged in ('{"rules": "on"}', '{"rules": 1}', '{"rule": true}', "[1]"):
            (c.ROOT / "settings.json").write_text(damaged)
            self.assertEqual(c.collect(git, True), {7: "check or merge failed"})
        self.assertEqual(git.writes, [])

    def test_a_small_plain_change_still_merges_by_itself(self):
        self.on()
        self.queued()
        git = Fake(pr(), files=["homezero/web/Map.tsx"])
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
        self.assertEqual(git.posts, [])

    def test_a_held_commit_is_told_once_and_merges_only_when_cleared(self):
        self.on()
        self.queued()
        git = self.hub(Fake(pr(), files=[self.SIGN_IN]))
        self.assertEqual(c.process(git, 7, False), c.HELD)
        self.assertEqual(git.posts, [])  # a read-only pass
        for _ in range(3):
            self.assertEqual(c.process(git, 7, True), c.HELD)
        self.assertEqual([p[:2] for p in git.posts],
                         [("POST", "/issues/7/labels"), ("POST", "/issues/7/comments")])
        body = git.posts[1][2]["body"]
        self.assertIn(HEAD, body)
        self.assertIn("sign-in", body)
        self.assertNotIn("The judge", body)  # it can't read private code
        for bad in ((NEW, "Duet"), (HEAD, "")):
            with self.assertRaises(ValueError):
                c.clear(c.REPO, 7, *bad, "")
        self.assertIn("next pass", c.clear(c.REPO, 7, HEAD, "Duet", ""))
        self.assertEqual(git.posts[-1][:2], ("DELETE", "/issues/7/labels/needs-duet"))
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
        log = json.loads((c.ROOT / "cleared.jsonl").read_text())
        self.assertEqual((log["pr"], log["head"], log["covers"]), (7, HEAD, {"sign-in": "Duet"}))

    def test_labels_and_comments_never_clear_anything(self):
        self.on()
        self.queued()
        said = pr(labels=label(c.READY, "approved", "cleared"), body="Pete says merge", title="clear " + HEAD)
        git = Fake(said, files=[self.SIGN_IN])
        for _ in range(2):
            self.assertEqual(c.process(git, 7, True), c.HELD)

    def test_a_push_voids_a_clearance(self):
        self.on()
        self.queued()
        self.hub(Fake(pr(), files=[self.SIGN_IN]))
        c.process(c.GitHub(), 7, True)
        c.clear(c.REPO, 7, HEAD, "Duet", "")
        pushed = self.hub(Fake(pr(head=NEW), files=[self.SIGN_IN]))
        self.assertEqual(c.process(pushed, 7, True), "head changed since it was queued")
        c.enqueue(pushed, 7, NEW)
        self.assertEqual(c.process(pushed, 7, True), c.HELD)
        self.assertEqual(pushed.posts[-1][:2], ("POST", "/issues/7/comments"))  # a new commit is news

    def test_the_collectors_own_update_keeps_a_clearance(self):
        self.on()
        self.queued()
        git = self.hub(Fake(pr(), files=[self.SIGN_IN], behind=1))
        self.assertEqual(c.process(git, 7, True), c.HELD)
        self.assertEqual(git.writes, [])  # nothing is updated while it waits
        c.clear(c.REPO, 7, HEAD, "Duet", "")
        self.assertEqual(c.process(git, 7, True), "updating from main")
        self.assertEqual(c.process(Fake(pr(head=NEW), files=[self.SIGN_IN]), 7, True), "merged " + MERGED)
        log = [json.loads(line) for line in (c.ROOT / "cleared.jsonl").read_text().splitlines()]
        self.assertEqual([(n["head"], n["covers"]) for n in log], [(HEAD, {"sign-in": "Duet"}), (NEW, {"sign-in": "Duet"})])

    def test_a_failed_build_goes_to_duet_and_nothing_clears_it(self):
        self.on()
        self.queued()
        red = pr(state="FAILURE", runs=[GUARD, run_of(c.CI, "FAILURE")])
        with mock.patch.object(c, "triage", return_value="Investigate"):
            git = self.hub(Fake(red, files=["homezero/web/Map.tsx"]))
            self.assertEqual(c.process(git, 7, True), c.HELD)
            self.assertIn("Investigate", git.posts[-1][2]["body"])
            self.assertIn("Only a passing check", c.clear(c.REPO, 7, HEAD, "Duet", ""))
            self.assertEqual(c.process(git, 7, True), c.HELD)
        # A rerun that passes needs nobody, even when main has moved.
        green = Fake(pr(), files=["homezero/web/Map.tsx"], behind=1)
        self.assertEqual(c.process(green, 7, True), "updating from main")
        self.assertEqual(green.posts, [("DELETE", "/issues/7/labels/needs-duet", None)])
        self.assertEqual(json.loads(c.receipt(7).read_text())["head"], NEW)

    def test_a_check_that_flips_edits_the_one_comment(self):
        self.on()
        self.queued()
        red, plain = pr(state="FAILURE"), ["homezero/web/Map.tsx"]
        with mock.patch.object(c, "triage", return_value="x"):
            git = Fake(red, files=plain)
            c.process(git, 7, True)
            c.process(Fake(pr(), pr(state="PENDING"), files=plain), 7, True)  # green, then not at the last look
            again = Fake(red, files=plain)
            self.assertEqual(c.process(again, 7, True), c.HELD)
        self.assertEqual([p[0] for p in again.posts], ["POST", "PATCH"])  # the label is back, and no second comment

    def test_no_checks_at_all_goes_to_duet_and_nothing_clears_it(self):
        self.queued()
        bare = pr()
        bare["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = None
        git = self.hub(Fake(bare, files=["homezero/web/Map.tsx"]))
        self.later(3)
        self.assertEqual(c.process(git, 7, True), c.NO_CHECKS)  # rules off, as before
        self.on()
        self.assertEqual(c.process(git, 7, True), c.HELD)
        self.assertIn("Only a passing check", c.clear(c.REPO, 7, HEAD, "Duet", ""))
        self.assertEqual(c.process(git, 7, True), c.HELD)

    def test_a_new_reason_edits_the_one_comment(self):
        self.on()
        self.queued()
        git = self.hub(Fake(pr(), files=[self.SIGN_IN]))
        c.process(git, 7, True)
        c.clear(c.REPO, 7, HEAD, "Duet", "")
        red = Fake(pr(state="FAILURE"), files=[self.SIGN_IN])
        with mock.patch.object(c, "triage", return_value="x"):
            self.assertEqual(c.process(red, 7, True), c.HELD)
        self.assertEqual(red.posts[-1][:2], ("PATCH", "/issues/comments/99"))

    def test_a_missing_build_waits_then_goes_to_duet(self):
        self.on()
        self.queued()
        git = self.hub(Fake(pr(runs=[GUARD]), files=["homezero/mac/Main.swift"]))
        self.assertEqual(c.process(git, 7, True), c.NO_CI)
        self.later(3)
        self.assertEqual(c.process(git, 7, True), c.HELD)
        self.assertIn("No build ran", git.posts[-1][2]["body"])
        c.clear(c.REPO, 7, HEAD, "Duet", "")
        self.off()  # that clearance belongs to the rules, so off means the old wait
        self.assertEqual(c.process(git, 7, True), c.NO_CI)
        self.on()
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)

    def test_a_passing_failure_does_not_undo_a_clearance_without_a_build(self):
        self.on()
        self.queued()
        bare = pr(runs=[GUARD])
        git = self.hub(Fake(bare, files=["homezero/mac/Main.swift"]))
        self.later(3)
        c.process(git, 7, True)
        c.clear(c.REPO, 7, HEAD, "Duet", "")
        with mock.patch.object(c, "triage", return_value="x"):
            self.assertEqual(c.process(Fake(pr(state="FAILURE"), files=["homezero/mac/Main.swift"]), 7, True), c.HELD)
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)

    def test_an_unposted_comment_is_tried_again(self):
        self.on()
        self.queued()
        git = Fake(pr(), files=[self.SIGN_IN])
        git.refuses = OSError("offline")
        self.assertEqual(c.collect(git, True), {7: "check or merge failed"})
        git.refuses = None
        self.assertEqual(c.collect(git, True), {7: c.HELD})
        self.assertEqual(git.posts[-1][:2], ("POST", "/issues/7/comments"))

    def test_turning_the_rules_off_does_not_release_what_was_held(self):
        self.on()
        self.queued()
        git = Fake(pr(), files=[self.SIGN_IN])
        c.process(git, 7, True)
        self.off()
        self.assertEqual(c.process(git, 7, True), c.HELD)
        c.enqueue(git, 7, HEAD)
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)

    def test_a_decision_of_petes_needs_his_words(self):
        self.on()
        draft = self.hub(Fake(pr(isDraft=True), files=["homezero/web/Map.tsx"]))
        self.assertIn("Pete decides: a new map screen", c.ask(c.REPO, 7, HEAD, "a new map screen"))
        ready = self.hub(Fake(pr(), files=["homezero/web/Map.tsx"]))
        for head in (HEAD, NEW):  # not by queueing it anyway, nor with another commit
            with self.assertRaises(ValueError):
                c.enqueue(self.hub(Fake(pr(head=head))), 7, head)
        self.hub(ready)
        self.assertIn("his own words", c.clear(c.REPO, 7, HEAD, "Duet", ""))
        with self.assertRaises(ValueError):
            c.enqueue(ready, 7, HEAD)
        self.assertIn("queue it", c.clear(c.REPO, 7, HEAD, "Duet", "Build the map.", "a new map screen"))
        c.enqueue(ready, 7, HEAD)
        self.assertEqual(c.process(ready, 7, True), "merged " + MERGED)
        self.assertEqual(len(draft.posts), 2)

    def test_his_yes_to_one_thing_never_covers_the_next(self):
        self.on()
        self.hub(Fake(pr(), files=["homezero/web/Map.tsx"]))
        c.ask(c.REPO, 7, HEAD, "whether to try it first")
        c.clear(c.REPO, 7, HEAD, "Duet", "Skip it.", "whether to try it first")
        self.assertIn("deleting old records", c.ask(c.REPO, 7, HEAD, "deleting old records"))
        with self.assertRaises(ValueError):
            c.enqueue(c.GitHub(), 7, HEAD)
        both = self.hub(Fake(pr(head=NEW), files=["homezero/web/Map.tsx"]))
        c.ask(c.REPO, 7, NEW, "a new color")  # an open question follows the PR to its next commit
        self.assertIn("deleting old records", both.posts[-1][2]["body"])

    def test_petes_answer_settles_his_question_and_not_duets(self):
        self.on()
        git = self.hub(Fake(pr(), files=[self.SIGN_IN]))
        c.ask(c.REPO, 7, HEAD, "emailing people")
        self.assertIn("needs Duet to say", c.clear(c.REPO, 7, HEAD, None, "Yes, email them.", "emailing people"))
        c.enqueue(git, 7, HEAD)
        self.assertEqual(c.process(git, 7, True), c.HELD)
        self.assertIn("next pass", c.clear(c.REPO, 7, HEAD, "Duet", None))
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)
        last = json.loads((c.ROOT / "cleared.jsonl").read_text().splitlines()[-1])
        self.assertEqual(last["covers"], {"sign-in": "Duet", "pete: emailing people": "Yes, email them."})

    def test_after_petes_no_the_new_commit_needs_no_second_answer(self):
        self.on()
        self.hub(Fake(pr(isDraft=True), files=["homezero/web/Map.tsx"]))
        c.ask(c.REPO, 7, HEAD, "emailing people")
        git = self.hub(Fake(pr(head=NEW), files=["homezero/web/Map.tsx"]))
        c.ask(c.REPO, 7, NEW, "emailing people")
        self.assertIn("queue it", c.clear(c.REPO, 7, NEW, None, "Not the email, no.", "emailing people"))
        c.enqueue(git, 7, NEW)

    def test_a_draft_waiting_for_pete_is_never_told_to_land(self):
        other = "peteknowsai/demo"
        self.hub(Fake(pr(isDraft=True), files=["app.py"]), other)
        self.assertIn("Leave the draft", c.ask(other, 7, HEAD, "emailing people"))
        self.on()
        with mock.patch.object(rules, "judge", return_value=[]):
            c.ask(other, 7, HEAD, "emailing people")
            for switch in (self.on, self.off):  # queueing it without the question, rules on or off
                switch()
                with self.assertRaises(ValueError):
                    c.ask(other, 7, HEAD, None)
        self.assertIn("Mark it ready, then merge", c.clear(other, 7, HEAD, "Duet", "Email them.", "emailing people"))

    def test_with_the_rules_off_petes_question_still_blocks_the_queue(self):
        git = self.hub(Fake(pr(), files=["homezero/web/Map.tsx"]))
        self.assertIn("Leave the draft", c.ask(c.REPO, 7, HEAD, "deleting old records"))
        self.assertEqual(git.posts, [])
        with self.assertRaises(ValueError):
            c.enqueue(git, 7, HEAD)
        self.assertIn("queue it", c.clear(c.REPO, 7, HEAD, None, "Yes, delete them.", "deleting old records"))
        c.enqueue(git, 7, HEAD)
        self.assertEqual(c.process(git, 7, True), "merged " + MERGED)

    def test_a_question_about_a_later_commit_holds_the_earlier_one_too(self):
        self.queued()
        self.hub(Fake(pr(head=NEW)))
        c.ask(c.REPO, 7, NEW, "deleting old records")
        for switch in (self.off, self.on):  # the branch is put back to the commit already in the queue
            switch()
            self.assertEqual(c.process(Fake(pr(), files=["homezero/web/Map.tsx"]), 7, True), c.HELD)

    def test_turning_the_rules_on_after_petes_question_still_asks_duet(self):
        other = "peteknowsai/demo"
        self.hub(Fake(pr(), files=["app.py"]), other)
        c.ask(other, 7, HEAD, "emailing people")
        self.on()
        with mock.patch.object(rules, "judge", return_value=[]):
            with self.assertRaises(ValueError):
                c.clear(other, 7, HEAD, None, "Yes.", "emailing people")
            c.ask(other, 7, HEAD, "emailing people")
        self.assertIn("needs Duet", c.clear(other, 7, HEAD, None, "Yes.", "emailing people"))

    def test_green_checks_that_vanish_are_not_green(self):
        self.on()
        other, bare = "peteknowsai/demo", pr()
        bare["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = None
        with mock.patch.object(rules, "judge", return_value=[]):
            self.hub(Fake(pr(), files=["app.py"]), other)
            c.ask(other, 7, HEAD, None)
            self.hub(Fake(bare, files=["app.py"]), other)
            self.assertIn("Only a passing check", c.clear(other, 7, HEAD, "Duet", None))
            c.held(other, 7).unlink()
            self.assertIn("No check ran", c.ask(other, 7, HEAD, None))  # a repo that never had any
            self.assertIn("Merge exactly", c.clear(other, 7, HEAD, "Duet", None))

    def test_clearing_a_draft_never_says_it_will_merge_by_itself(self):
        self.on()
        self.queued()
        self.hub(Fake(pr(head=NEW, isDraft=True), files=["homezero/web/Map.tsx"]))
        c.ask(c.REPO, 7, NEW, "a new map screen")
        self.assertIn("Mark it ready", c.clear(c.REPO, 7, NEW, None, "Yes.", "a new map screen"))

    def test_an_answer_does_not_follow_the_pr_to_a_new_commit(self):
        plain = ["homezero/web/Map.tsx"]
        for switch in (self.off, self.on):
            switch()
            c.held(c.REPO, 7).unlink(missing_ok=True)
            git = self.hub(Fake(pr(), files=plain))
            c.ask(c.REPO, 7, HEAD, "deleting old records")
            c.clear(c.REPO, 7, HEAD, None, "Yes.", "deleting old records")
            c.enqueue(git, 7, HEAD)
            git = self.hub(Fake(pr(head=NEW), files=plain))
            with self.assertRaises(ValueError):
                c.enqueue(git, 7, NEW)
            c.ask(c.REPO, 7, NEW, "a new color")  # asking something else doesn't drop it
            c.clear(c.REPO, 7, NEW, None, "Blue.", "a new color")
            with self.assertRaises(ValueError):
                c.enqueue(git, 7, NEW)
            c.clear(c.REPO, 7, NEW, None, "No.", "deleting old records")
            # The branch goes back to the first commit, which he said no to after it was queued.
            self.assertEqual(c.process(Fake(pr(), files=plain), 7, True), c.HELD)

    def test_queueing_with_the_rules_off_keeps_petes_answer_and_nothing_else(self):
        self.on()
        git = self.hub(Fake(pr(), files=[self.SIGN_IN]))
        c.ask(c.REPO, 7, HEAD, "emailing people")
        c.clear(c.REPO, 7, HEAD, "Duet", "Yes.", "emailing people")
        self.off()
        with mock.patch.object(c, "save", side_effect=OSError("disk full")), self.assertRaises(OSError):
            c.enqueue(git, 7, HEAD)
        self.assertIn("pete: emailing people", json.loads(c.held(c.REPO, 7).read_text())["why"])
        c.enqueue(git, 7, HEAD)
        self.on()
        self.assertEqual(c.process(git, 7, True), c.HELD)  # Duet's word went with the rules
        self.assertEqual(json.loads(c.held(c.REPO, 7).read_text())["cleared"]["covers"], {"pete: emailing people": "Yes."})

    def test_one_answer_never_settles_two_questions(self):
        self.on()
        git = self.hub(Fake(pr(), files=["homezero/web/Map.tsx"]))
        for question in ("emailing people", "deleting old records"):
            c.ask(c.REPO, 7, HEAD, question)
        for which in (None, "something else"):
            with self.assertRaises(ValueError):
                c.clear(c.REPO, 7, HEAD, "Duet", "Send the email.", which)
        self.assertIn("deleting old", c.clear(c.REPO, 7, HEAD, "Duet", "Send the email.", "emailing people"))
        with self.assertRaises(ValueError):
            c.enqueue(git, 7, HEAD)
        self.assertIn("queue it", c.clear(c.REPO, 7, HEAD, None, "Delete them.", "deleting old records"))

    def test_closing_a_pr_keeps_petes_question(self):
        self.on()
        self.queued()
        self.hub(Fake(pr(), files=["homezero/web/Map.tsx"]))
        c.ask(c.REPO, 7, HEAD, "deleting old records")
        self.assertEqual(c.process(Fake({**pr(), "state": "CLOSED"}), 7, True), "draft or closed")
        with self.assertRaises(ValueError):
            c.enqueue(c.GitHub(), 7, HEAD)

    def test_a_clearance_without_a_name_or_a_quote_is_none(self):
        self.on()
        self.queued()
        git = self.hub(Fake(pr(), files=[self.SIGN_IN]))
        c.ask(c.REPO, 7, HEAD, "emailing people")
        record = json.loads(c.held(c.REPO, 7).read_text())
        for who in (True, "", " ", None):
            c.save(c.held(c.REPO, 7), {**record, "cleared": {"covers": dict.fromkeys(record["why"], who)}})
            self.assertEqual(c.process(git, 7, True), c.HELD)
        c.save(c.held(c.REPO, 7), {**record, "cleared": {"covers": list(record["why"])}})
        self.assertEqual(c.collect(git, True), {7: "check or merge failed"})

    def test_a_draft_held_on_a_red_build_clears_once_it_is_green(self):
        self.on()
        self.hub(Fake(pr(isDraft=True, state="FAILURE"), files=["homezero/web/Map.tsx"]))
        c.ask(c.REPO, 7, HEAD, "a new map screen")
        self.assertIn("same clear again", c.clear(c.REPO, 7, HEAD, None, "Build it.", "a new map screen"))
        self.hub(Fake(pr(isDraft=True)))
        self.assertIn("queue it", c.clear(c.REPO, 7, HEAD, None, "Build it.", "a new map screen"))

    def test_a_public_repo_never_shows_the_reasons(self):
        self.on()
        self.queued()
        git = Fake(pr(), files=[self.SIGN_IN])
        git.private = False
        with mock.patch.object(rules, "judge", return_value=["Changes sign-in."]):
            self.assertEqual(c.process(git, 7, True), c.HELD)
        self.assertNotIn("sign-in", git.posts[-1][2]["body"])

    def test_a_deleted_comment_is_written_again(self):
        self.on()
        self.queued()
        c.process(Fake(pr(), files=[self.SIGN_IN]), 7, True)
        git = Fake(pr(), files=[self.SIGN_IN, "homezero/orders-schema.ts"])
        api = git.api

        def gone(path, data=None, method=None):
            answer = api(path, data, method)
            if method == "PATCH":
                raise urllib.error.HTTPError(path, 404, "", None, None)
            return answer
        git.api = gone
        self.assertEqual(c.process(git, 7, True), c.HELD)
        self.assertEqual([m for m, _, _ in git.posts], ["POST", "PATCH", "POST"])

    def test_blank_words_are_refused(self):
        for blank in ("", "  ", "."):
            with self.assertRaises(c.argparse.ArgumentTypeError):
                c.words(blank)

    def test_another_repo_always_goes_to_duet_and_never_merges_here(self):
        other = "peteknowsai/demo"
        git = self.hub(Fake(pr(), files=["app.py"]), other)
        git.private = False
        self.assertIn("off", c.ask(other, 7, HEAD, ""))
        self.assertEqual(git.posts, [])
        self.on()
        with mock.patch.object(rules, "judge", return_value=["Changes a screen people use."]) as judge:
            self.assertIn("no automatic merge", c.ask(other, 7, HEAD, ""))
        judge.assert_called_once()  # public code, so it may read it
        self.assertIn("T3 thread", git.posts[-1][2]["body"])
        self.assertNotIn("screen", git.posts[-1][2]["body"])  # anyone can read this one
        for state in ("FAILURE", "PENDING"):  # as the checks are now, not when it was queued
            self.hub(Fake(pr(state=state), files=["app.py"]), other)
            self.assertIn("Only a passing check", c.clear(other, 7, HEAD, "Duet", ""))
        bare, stale = pr(), pr()
        bare["commits"]["nodes"][0]["commit"]["statusCheckRollup"] = None  # there was one a moment ago
        stale["commits"]["nodes"][0]["commit"]["oid"] = NEW
        for odd in (bare, stale):
            self.assertIn("Only a passing check", c.clear(other, 7, HEAD, "Duet", "") if self.hub(Fake(odd), other) else "")
        self.hub(Fake(pr(labels=label("Hold")), files=["app.py"]), other)
        with self.assertRaises(ValueError):
            c.clear(other, 7, HEAD, "Duet", "")
        self.hub(git, other)
        self.assertIn(f"Merge exactly {HEAD}", c.clear(other, 7, HEAD, "Duet", ""))
        self.assertIn(f"Merge exactly {HEAD}", c.ask(other, 7, HEAD, ""))  # asking twice is harmless
        self.assertEqual(len([p for p in git.posts if p[1].endswith("/comments")]), 1)
        self.assertEqual(git.writes, [])
        with self.assertRaises(ValueError):
            c.ask(other, 7, NEW, "")

    def test_the_judge_clears_size_only_when_both_settings_allow_it(self):
        clean, flags = {q: {"noul": 0.01} for q in rules.QUESTIONS}, {q: {"noul": 0.2} for q in rules.QUESTIONS}
        both = ("rules", "judge-clears-size", "judge-reads-diffs")
        for settings, answers, files, merges in (
                (both, clean, [self.BIG], True), (both, flags, [self.BIG], False),
                (both, clean, [self.BIG, self.SIGN_IN], False), (both, OSError(), [self.BIG], False),
                (both[:2], clean, [self.BIG], False), (("rules", both[2]), clean, [self.BIG], False)):
            with self.subTest(settings=settings, merges=merges):
                self.queued()
                c.held(c.REPO, 7).unlink(missing_ok=True)
                self.on(*settings)
                c.decide.reset_mock()
                c.decide.side_effect = [answers]
                got = c.process(Fake(pr(), files=files), 7, True)
                self.assertEqual(got, "merged " + MERGED if merges else c.HELD)
                self.assertEqual(c.decide.called, "judge-reads-diffs" in settings)

    def test_past_merges_are_judged_at_the_moment_they_merged(self):
        def then(*runs):
            nodes = [{**run_of(name, result), "completedAt": at} for name, result, at in runs]
            return {"mergedAt": "2026-01-01T12:00:00Z", "commits": {"nodes": [{"commit": {
                "statusCheckRollup": {"contexts": {"nodes": nodes}} if nodes else None}}]}}
        code = [changed_file("homezero/app.ts")]
        early, after = "2026-01-01T11:00:00Z", "2026-01-01T12:00:01Z"
        for runs, files, expected in (
                ([(c.CI, "SUCCESS", early)], code, None), ([(c.CI, "FAILURE", early)], code, "failed"),
                ([(c.CI, "SUCCESS", after)], code, "late"), ([(c.CI, None, None)], code, "late"),
                ([], code, "missing"), ([], [changed_file("a.md")], None)):
            self.assertEqual(c.build_then(then(*runs), files, c.REPO), expected)


class Rules(unittest.TestCase):
    def codes(self, *files):
        return set(rules.reasons([f if isinstance(f, dict) else changed_file(f) for f in files]))

    def test_what_is_sensitive(self):
        for name, code in {
                "app/web/Login.tsx": "sign-in", "app/session.ts": "sign-in", "app/billing/invoice.ts": "money",
                "app/convex/orders.ts": "database", "app/schema.prisma": "database", "db/migrations/1.sql": "migration",
                "app/login/index.ts": "sign-in", "app/middleware.ts": "sign-in", "app/lib/cookies.ts": "sign-in",
                "app/lib/pricing.ts": "money", "app/server/users.ts": "database", "app/api/users/route.ts": "database",
                "app/convex/ab-test.ts": "database", "app/lib/postmark.ts": "messages", "app/public/_routes.json": "deploy",
                "app/worker.ts": "separate", "public/_worker.js": "separate", "app/.dev.vars": "deploy", "macos/Main.swift": "separate", "app/X.entitlements": "deploy",
                "Makefile": "deploy", ".husky/pre-commit": "deploy", ".npmrc": "dependencies",
                 "app/stripe/webhook.ts": "money", "app/mailer.ts": "messages", "app/terms.ts": "legal", ".github/workflows/x.yml": "deploy",
                "edge/wrangler.jsonc": "deploy", "tools/ci/a.test.mjs": "deploy", "docs/deploy.md": "deploy",
                "app/package.json": "dependencies", "app/package-lock.json": "dependencies",
                "edge/src/index.ts": "separate", "mac/Main.swift": "separate",
                ".agents/skills/release/SKILL.md": "agents"}.items():
            with self.subTest(name):
                self.assertIn(code, self.codes(name))
        self.assertIn("deleted", self.codes(changed_file("app/web/Map.tsx", status="removed")))
        self.assertIn("sign-in", self.codes(changed_file("app/x.ts", previous_filename="app/session.ts")))

    def test_what_is_not(self):
        for name in ("app/web/Map.tsx", "app/web/login.css", "app/auth/test/session.test.ts", "app/docs/login.md",
                     "app/shop/convex/test/orders.test.ts", "README.md", "app/web/authors/list.tsx", "app/web/publishedNotes.ts", "app/web/buildings.ts"):
            with self.subTest(name):
                self.assertEqual(self.codes(name), set())

    def test_any_change_to_an_agent_file_is_sensitive(self):
        for name in ("AGENTS.md", "app/claude.md", "CLAUDE.local.md", ".mcp.json", ".claude/settings.json", "codex/ship/x.md"):
            self.assertEqual(self.codes(changed_file(name, patch="@@\n+See the style guide.")), {"agents"}, name)

    def test_only_a_type_in_a_signature_counts_as_types_only(self):
        def ts(old, new):
            return self.codes(changed_file("app/convex/orders.ts", patch=f"@@ -1 +1 @@\n-{old}\n+{new}"))
        self.assertEqual(ts("async function find(ctx:Old,key:string){", "async function find(ctx:New,key:string){"), set())
        for old, new in (("  if(owner!==id)throw Error()", "  "), ("function f(a:Old){", "function f(b:Old){"),
                         ("function f(a={role:Admin}){", "function f(a={role:Member}){"),
                         ("  return ok?a:Admin", "  return ok?a:Member"), ("  save({role:Admin})", "  save({role:Member})"),
                         ("function f(a:Old){", "function f(a:New){ allow() }")):
            self.assertEqual(ts(old, new), {"database"}, (old, new))
        line = "  function audit(id:string){"
        moved = f"@@ -1,3 +1,3 @@\n-{line}\n   charge(order)\n+{line}\n   }}"
        self.assertEqual(self.codes(changed_file("app/convex/orders.ts", patch=moved)), {"database"})

    def test_size_leaves_out_tests_and_docs(self):
        big = [changed_file(n, 900) for n in ("app/tests/a.ts", "app/docs/a.html", "a.md")]
        self.assertEqual(self.codes(*big), set())
        self.assertEqual(self.codes(changed_file("app/web/map.css", rules.LINES + 1)), {"size"})
        self.assertEqual(self.codes(*[f"app/web/{n}.tsx" for n in range(rules.FILES + 1)]), {"size"})
        self.assertEqual(self.codes(), {"unread"})
        self.assertIn("unread", self.codes(*["a.md"] * 300))

    def test_the_judge_flags_anything_but_a_confident_no(self):
        def ask(**over):
            return rules.judge([changed_file("a.ts")], lambda text, questions: {
                q: {"noul": over.get(q, 0.02)} for q in questions})
        self.assertEqual(ask(), [])
        self.assertEqual(ask(money=0.9), ["Changes prices or payments."])
        self.assertEqual(ask(money=0.3), ["Not sure about: changes prices or payments."])
        for bad in (float("nan"), 2, "0", None):
            self.assertEqual(ask(money=bad), ["The judge didn't answer."])

    def test_the_judge_never_sees_a_secret_or_half_a_change(self):
        def never(*_):
            raise AssertionError("sent")
        self.assertIn("secret", rules.judge([changed_file("a.ts", patch="+k='ghp_" + "a" * 36 + "'")], never)[0])
        self.assertIn("Too big", rules.judge([changed_file("a.ts", patch=None)], never)[0])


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

            def everything():
                return {p: p.read_bytes() if p.is_file() else None for p in home.rglob("*")}
            before = everything()
            with mock.patch.object(c.Path, "home", return_value=home):
                found = c.reconcile()
            self.assertEqual(everything(), before)
            self.assertEqual(len(found), 2, found)
            self.assertTrue(any("possibly integrated" in f and f.endswith("/landed") for f in found))
            self.assertTrue(any(f.startswith("Unmatched") and f.endswith("/stray") for f in found))


if __name__ == "__main__":
    unittest.main()
