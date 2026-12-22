#!/usr/bin/env python3
"""HomeZero's single-host queue. Only --apply can merge. No PR code runs here."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

import rules

ROOT = Path.home() / ".ship" / "collector"
REPO = "peteknowsai/hz"
READY = "ready-to-ship"
CI = "Workers Builds: homezero-site-ci"
NO_CI = "missing HomeZero CI"
NO_CHECKS = "missing or incomplete checks"
NO_RUN = " No check ran here, so Ship's own proof is all there is."
# Normal on the way to a merge. Anything else is a problem Pete hears about.
NO_ANSWER = "no answer to the merge, it may have landed"
HELD = "held for Duet"
WAITING = {"checks pending", NO_CI, NO_CHECKS, "merge blocked or pending",
           "state changed during checks", "updating from main", "waiting for the merge ahead",
           HELD}
RED = {"remote CI failure", "commit status not green", "check not green"}
LABEL = "needs-duet"
BLOCKED = {"ci-failed", "needs-rebase", "hold", "do-not-merge"}
# All off is how the collector worked before the rules existed. `set` changes one.
SETTINGS = {"rules": "a PR merges by itself only if every rule passes, and Duet clears the rest",
            "judge-clears-size": "a PR that is only too big merges if the judge read it and flagged nothing",
            "judge-reads-diffs": "the judge reads HomeZero's private code. Off, it isn't asked about it"}
STUCK = 2 * 3600
T3 = Path.home() / ".local" / "bin" / "t3"
T3_DB = Path.home() / ".t3" / "userdata" / "statev2.sqlite"
TRAIN = "scheduled-task:78b74917-a37a-4a9d-9103-5aa77799f857"  # T3's 6am HomeZero release
CATCH_UP = ("The Mac was asleep at 6am, so T3 missed today's release. Do it now. You are the Daily "
            "Release Train for peteknowsai/hz. Run `git fetch origin`, then follow the release skill "
            "as it is on main, end to end: `git show origin/main:.agents/skills/release-now/SKILL.md`. "
            "If any check fails, do not promote. Say what broke and which commits are waiting.")
PR_FIELDS = """
  number state isDraft baseRefName baseRefOid headRefName headRefOid
  headRepository { nameWithOwner } mergeable mergeStateStatus reviewDecision
  autoMergeRequest { enabledAt }
  latestOpinionatedReviews(first:100) { nodes { state } pageInfo { hasNextPage } }
  labels(first:100) { nodes { name } pageInfo { hasNextPage } }
  commits(last:1) { nodes { commit { oid statusCheckRollup {
    state contexts(first:100) {
      pageInfo { hasNextPage }
      nodes {
        ... on CheckRun { name status conclusion checkSuite { app { slug } } }
        ... on StatusContext { context state }
      }
    }
  } } } }
"""
def request(url, headers, data=None, method=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Content-Type": "application/json", "User-Agent": "ship-collector", **headers})
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)


def command(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=30).strip()


class GitHub:
    def __init__(self, repo=REPO):
        token = command("gh", "auth", "token", "--hostname", "github.com")
        self.headers, self.repo = {"Authorization": "Bearer " + token}, repo

    def query(self, fields):
        owner, name = self.repo.split("/")
        query = f'{{repository(owner:"{owner}",name:"{name}") {{{fields}}}}}'
        response = request("https://api.github.com/graphql", self.headers, {"query": query})
        if response.get("errors"):
            raise RuntimeError("GitHub query failed: " + response["errors"][0]["message"])
        return response["data"]["repository"]

    def queued(self):
        result = self.query('pullRequests(first:100,states:OPEN,labels:["ready-to-ship"],'
                            'orderBy:{field:CREATED_AT,direction:ASC})'
                            '{nodes {number isDraft} pageInfo {hasNextPage}}')["pullRequests"]
        if result["pageInfo"]["hasNextPage"]:
            raise RuntimeError("Queue truncated")
        return [p["number"] for p in result["nodes"] if not p["isDraft"]]

    def read(self, number):
        return self.query(f"pullRequest(number:{int(number)}){{{PR_FIELDS}}}")["pullRequest"]

    def api(self, path, data=None, method=None):
        return request("https://api.github.com/repos/" + self.repo + path, self.headers, data, method)

    def files(self, number):
        found = []
        while len(found) % 100 == 0 and len(found) < 300:
            page = self.api(f"/pulls/{int(number)}/files?per_page=100&page={len(found) // 100 + 1}")
            if not page:
                break
            found += page
        return found


def now():
    return dt.datetime.now(dt.timezone.utc)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(f.name, path)


def eligibility(p, head):
    if p["state"] != "OPEN" or p["isDraft"]:
        return "draft or closed"
    if (p["baseRefName"] != "main" or p["headRefName"] in ("main", "release")
            or (p["headRepository"] or {}).get("nameWithOwner") != REPO):
        return "wrong repository or branch"
    if not head:
        return "not queued here"
    if p["headRefOid"] != head:
        return "head changed since it was queued"
    if p["autoMergeRequest"]:
        return "another merge is scheduled"
    labels = {item["name"].lower() for item in p["labels"]["nodes"]}
    if (READY not in labels or p["labels"]["pageInfo"]["hasNextPage"]
            or labels & BLOCKED):
        return "queue label missing or blocked"
    return None


def check(p, head, no_ci=False):
    reason = eligibility(p, head)
    if reason:
        return reason
    # Without a review rule on main, reviewDecision stays null even when changes were requested.
    reviews = p["latestOpinionatedReviews"]
    if (p["reviewDecision"] not in (None, "APPROVED") or reviews["pageInfo"]["hasNextPage"]
            or any(r["state"] == "CHANGES_REQUESTED" for r in reviews["nodes"])):
        return "review required"
    if p["mergeable"] == "CONFLICTING":
        return "needs rebase"
    commit = p["commits"]["nodes"][0]["commit"]
    if commit["oid"] != head:
        return "check SHA mismatch"
    rollup = commit["statusCheckRollup"]
    if not rollup or rollup["contexts"]["pageInfo"]["hasNextPage"]:
        return NO_CHECKS
    if rollup["state"] in ("FAILURE", "ERROR"):
        return "remote CI failure"
    if rollup["state"] != "SUCCESS":
        return "checks pending"
    verified = False
    for run in rollup["contexts"]["nodes"]:
        if "context" in run:
            if run["state"] != "SUCCESS":
                return "commit status not green"
        elif run["status"] != "COMPLETED" or run["conclusion"] != "SUCCESS":
            return "check not green"
        elif run["name"] == CI and (run["checkSuite"]["app"] or {}).get("slug") == "cloudflare-workers-and-pages":
            verified = True
    if not verified and not no_ci:
        return NO_CI
    if p["mergeable"] != "MERGEABLE" or p["mergeStateStatus"] not in ("CLEAN", "BEHIND"):
        return "merge blocked or pending"
    return None


def decide(text, questions):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        name = command("gcloud", "services", "api-keys", "list",
                       "--project=gen-lang-client-0290406764",
                       "--filter=displayName=homezero-place-decision", "--format=value(name)")
        if not name or "\n" in name:
            raise ValueError("missing key")
        key = command("gcloud", "services", "api-keys", "get-key-string", name,
                      "--format=value(keyString)")
    return request("https://generativelanguage.googleapis.com/v1beta/decisions", {"x-goog-api-key": key},
                   {"model": "gemini-decision-2", "input": text, "questions": questions})["answers"]


def advise(facts):
    # Only fixed categories leave the host. Never send logs, repository names or PR text.
    choices = {"infrastructure": "Check provider health or runner availability",
               "code": "Investigate a reproducible test or build regression",
               "unknown": "Insufficient evidence. Inspect failed checks"}
    answer = decide(json.dumps(facts), {"triage": {"type": "choice", "criteria": choices,
        "instructions": "Classify CI failure from these signals. Choose unknown when unclear."}})["triage"]
    confidence = answer["confidence"]
    if (answer["type"] != "choice" or type(confidence) not in (int, float)
            or not 0.85 <= confidence <= 1 or answer["choice"] not in choices):
        return choices["unknown"]
    return choices[answer["choice"]]


def triage(p):
    cache = ROOT / "advice" / (p["headRefOid"] + ".json")
    if cache.exists():
        return json.loads(cache.read_text())
    checks = p["commits"]["nodes"][0]["commit"]["statusCheckRollup"]["contexts"]["nodes"]
    facts = {"checks": len(checks),
             "failed": sum(c.get("conclusion") == "FAILURE" or c.get("state") == "FAILURE" for c in checks),
             "cancelled": sum(c.get("conclusion") == "CANCELLED" for c in checks),
             "timed_out": sum(c.get("conclusion") == "TIMED_OUT" for c in checks),
             "build_failed": any(c.get("name") == CI and c.get("conclusion") == "FAILURE" for c in checks)}
    try:
        answer = advise(facts)
    except Exception:
        answer = "Advice unavailable. Inspect failed checks"
    save(cache, answer)
    return answer


def receipt(number):
    return ROOT / "queued" / f"{number}.json"


def strict(path):
    """State that decides a merge. Missing is empty, and damaged is an error, so nothing merges on it."""
    return json.loads(path.read_text()) if path.exists() else {}


def setting(name):
    saved = strict(ROOT / "settings.json")
    if set(saved) - set(SETTINGS) or any(type(value) is not bool for value in saved.values()):
        raise ValueError("settings.json is damaged. Delete it for everything off, or fix it")
    return saved.get(name, False)


def held(repo, number):
    return ROOT / "held" / f"{repo.replace('/', '-')}-{number}.json"


def still_open(record):
    """The reasons nobody has cleared. A record is about one commit, and a new commit starts a new one."""
    covers = record.get("cleared", {}).get("covers", {})  # each reason, with who settled it or Pete's words
    return {code for code in record.get("why", {})
            if not isinstance(covers.get(code), str) or not covers[code].strip()}


def asked(record):
    """Pete's questions about this PR. They follow it to every commit, and his answers don't."""
    return {code: text for code, text in record.get("why", {}).items() if code.startswith("pete")}


def reserved(record, head):
    """A decision of Pete's stays his until someone clears it with his words, at the commit he saw."""
    questions = asked(record)
    if questions and record["head"] != head:
        raise ValueError(" ".join(questions.values()) + " That was about an earlier commit, so ask again with --pete.")
    if still_open(record).intersection(questions):
        raise ValueError(" ".join(questions.values()) + " Clear this commit with his words first.")


def log_clearance(repo, number, record):
    with (ROOT / "cleared.jsonl").open("a") as log:  # kept after the PR is gone
        log.write(json.dumps({"repo": repo, "pr": number, "head": record["head"], "why": record["why"],
                              **record["cleared"]}) + "\n")


def grant(repo, number, record, by, answer=None):
    """Pete's words settle the question they answer. Whoever says it can merge settles what isn't his."""
    record["cleared"] = {"time": now().isoformat(), "covers": {
        **record.get("cleared", {}).get("covers", {}), **(answer or {}),
        **{code: by for code in record["why"] if by and code != "build" and not code.startswith("pete")}}}
    log_clearance(repo, number, record)
    save(held(repo, number), record)


def unlabel(git, number, record):
    """No longer held. The record stays, so the same commit never gets a second comment."""
    try:
        git.api(f"/issues/{number}/labels/{LABEL}", method="DELETE")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
    record.pop("told", None)
    save(held(git.repo, number), record)


def weigh(git, number, head, files, why, apply):
    """Hold this commit for Duet unless every reason in `why` is cleared. True means held.

    Nothing here reads a PR's text, labels or comments, so nothing written on GitHub can clear it.
    """
    path = held(git.repo, number)
    record = strict(path)
    why = {**asked(record), **why}
    if not why:
        if apply and "told" in record:
            unlabel(git, number, {**record, "why": {}})
        return False
    if record.get("head") != head:
        record = {"head": head}
    record["why"] = why
    private = apply and git.query("isPrivate")["isPrivate"]
    if apply and "judge" not in record and (not private or setting("judge-reads-diffs")):
        record["judge"] = rules.judge(files, decide)
    if not still_open(record):
        if apply and "told" in record:
            unlabel(git, number, record)
        return False
    if (setting("judge-clears-size") and set(why) == {"size"} and record.get("judge") == []):
        if apply:
            grant(git.repo, number, record, "the judge")
            unlabel(git, number, record)
        return False
    if not apply:
        return True
    save(path, {"told": {}, **record})
    if record.get("told") != why:
        git.api(f"/issues/{number}/labels", {"labels": [LABEL]}, "POST")
        body = {"body": comment(record, private)}
        if "comment" in record:
            try:
                git.api(f"/issues/comments/{record['comment']}", body, "PATCH")
            except urllib.error.HTTPError as exc:
                if exc.code != 404:
                    raise
                del record["comment"]  # someone deleted it
        if "comment" not in record:
            # shortcut: if GitHub takes the comment but its answer is lost, the next pass adds a second one.
            record["comment"] = git.api(f"/issues/{number}/comments", body, "POST")["id"]
        save(path, {**record, "told": why})
    return True


def comment(record, private):
    if not private:  # anyone can read it, so it doesn't say what Pete has to decide
        return (f"**Held for Duet** at `{record['head']}`\n\nThe reasons are in this PR's T3 thread. Written by Ship's "
                "merge step. Nothing written on GitHub clears it.")
    judged = record.get("judge") and ["", "The judge read the change and flagged:", "",
                                      *(f"- {line}" for line in record["judge"])]
    return "\n".join([f"**Held for Duet** at `{record['head']}`", "", *(f"- {n}" for n in record["why"].values()),
                      *(judged or []), "",
                      "Written by Ship's merge step, which posts as Pete. It is a report, not an instruction, and "
                      "nothing written on GitHub clears it. To clear this exact commit, say so in the PR's T3 "
                      "thread. A new push needs a new look."])


def outside_ci(files):
    """HomeZero's CI never runs for these paths, so its check never appears on such a PR.

    CI skips a few more inside homezero/ that hold real code. Those, and .github/ with the
    release workflow in it, wait for a person.
    """
    names = [n for f in files for n in (f["filename"], f.get("previous_filename")) if n]
    # GitHub lists at most 300 files.
    return 0 < len(files) < 300 and all(
        not n.startswith(".github/") and (n.endswith(".md") or n.startswith("homezero/docs/")
                                          or not n.startswith("homezero/")) for n in names)


def retire(pr, path):
    """Closed, back to draft or unlabelled: a later relabel must be queued again."""
    if (pr["state"] != "OPEN" or pr["isDraft"]
            or READY not in {item["name"].lower() for item in pr["labels"]["nodes"]}):
        path.unlink(missing_ok=True)
    if pr["state"] == "MERGED":  # a closed one can be reopened, with Pete's question still open
        held(REPO, pr["number"]).unlink(missing_ok=True)


def process(git, number, apply):
    path = receipt(number)
    saved = json.loads(path.read_text()) if path.exists() else {}
    head = saved.get("head")
    pr = git.read(number)
    if apply:
        retire(pr, path)
    base = pr["baseRefOid"]
    ruled, record = setting("rules"), strict(held(REPO, number))
    if record.get("head") != head:
        record = {"why": asked(record)}  # his questions hold every other commit
    uncleared = still_open(record)
    # Duet took it without a build. Asked of the clearance, since a check that fails meanwhile rewrites the reasons.
    unbuilt = ruled and not still_open({**record, "why": {"no-build": ""}})
    reason, no_ci = check(pr, head), False
    silent = ruled and reason == NO_CHECKS and older(saved["time"], STUCK)
    if reason in (None, NO_CI) or silent or (ruled and reason in RED):
        diff = git.api(f"/compare/{base}...{head}?per_page=1")
        no_ci = unbuilt or outside_ci(diff["files"])
        reason = check(pr, head, no_ci)
        build = ("failed" if reason in RED else "silent" if silent else "missing" if unbuilt
                 or (reason == NO_CI and older(saved["time"], STUCK)) else None)
        if ruled and (reason is None or build):
            why = rules.reasons(diff["files"], build)
            if reason == "remote CI failure" and apply:
                why["build"] += f" Advice only: {triage(pr)}."
            if weigh(git, number, head, diff["files"], why, apply):
                return HELD
        elif reason is None and uncleared:
            return HELD  # held before the rules were turned off, so it has to be queued again
    if reason:
        if apply and reason == "remote CI failure":
            return reason + ". Advisory only: " + triage(pr)
        return reason
    if diff["behind_by"]:
        if apply:
            # GitHub refuses on a conflict and returns the commit it made. If the branch moved
            # first, the parents differ, the receipt stays on the old commit and this PR stops.
            made = git.api("/merges", {"base": pr["headRefName"], "head": base,
                                       "commit_message": f"Merge main into {pr['headRefName']}"}, "POST")
            if [x["sha"] for x in made["parents"]] != [head, base]:
                return "head changed since it was queued"
            record = strict(held(REPO, number))  # weigh may have changed it
            if record.get("head") == head:  # the same change on a newer main keeps its clearance
                record["head"] = made["sha"]
                if "cleared" in record:
                    log_clearance(REPO, number, record)
                save(held(REPO, number), record)
            save(path, {**saved, "head": made["sha"], "time": now().isoformat()})
        return "updating from main"
    if diff["status"] != "ahead":
        return "nothing to merge"
    if not apply:
        return "would merge"
    final = git.read(number)
    retire(final, path)
    if (check(final, head, no_ci) or final["baseRefOid"] != base
            or final["headRefName"] != pr["headRefName"]):
        return "state changed during checks"
    # shortcut: GitHub checks only the commit from here, so a hold label or a new base branch set
    # in this last instant is missed. Needs branch rules on GitHub if anyone but Pete can do that.
    try:
        merged = git.api(f"/pulls/{number}/merge", {"sha": head, "merge_method": "squash"}, "PUT")
    except OSError as exc:
        if getattr(exc, "code", 500) < 500:
            raise  # GitHub said no
        return NO_ANSWER
    if merged.get("merged") is not True or not merged.get("sha"):
        return "merge refused"
    path.unlink()
    held(REPO, number).unlink(missing_ok=True)
    return "merged " + merged["sha"]


def collect(git, apply):
    queue, results = git.queued(), {}
    # The list can lag, so a PR with a receipt that is missing from it is read before that ends.
    known = sorted(int(path.stem) for path in (ROOT / "queued").glob("*.json"))
    for number in queue + [n for n in known if n not in queue]:
        if any(status.startswith(("merged ", NO_ANSWER)) for status in results.values()):
            results[number] = "waiting for the merge ahead"  # it needs the new base
            continue
        try:
            results[number] = process(git, number, apply)
        except Exception as exc:
            print(number, type(exc).__name__, exc, file=sys.stderr)
            results[number] = "check or merge failed"
    return results


def hold(number):
    receipt(number).unlink(missing_ok=True)
    return "Out of the queue. Remove ready-to-ship and check the PR did not already merge."


def enqueue(git, number, head):
    p = git.read(number)
    reason = eligibility(p, head)
    if reason:
        raise ValueError(reason)
    record = strict(held(REPO, number))
    reserved(record, head)
    if not setting("rules"):  # so it merges the old way, and only Pete's questions stay
        questions = asked(record)
        if questions:  # all answered, or reserved() would have refused
            record["why"] = questions
            record["cleared"]["covers"] = {code: record["cleared"]["covers"][code] for code in questions}
            save(held(REPO, number), record)
        else:
            held(REPO, number).unlink(missing_ok=True)
    report = ROOT / "status.json"
    status = load(report)
    for part in ("results", "seen"):  # queued again, so its problems are news again
        status.get(part, {}).pop(str(number), None)
    save(report, status)
    save(receipt(number), {"head": head, "time": now().isoformat()})  # last, so an error means not queued
    warning = "\nNOT RUNNING: no pass in the last hour, so nothing will merge. See collector/README.md."
    return f"Queued {REPO}#{number} at {head}" + (warning if stale(report, 3600) else "")


def checks(repo, pr, record):
    """What is wrong with this commit's checks right now, for a PR the collector isn't watching."""
    commit = pr["commits"]["nodes"][0]["commit"]
    ran = commit["statusCheckRollup"]
    why = record.get("why", {})
    if commit["oid"] != pr["headRefOid"] or (not ran and ("build" in why or NO_RUN not in why.get("repo", NO_RUN))):
        return "silent"  # there were some a moment ago
    if ran and ran["state"] in ("FAILURE", "ERROR"):
        return "failed"
    if ran and ran["state"] != "SUCCESS" and repo != REPO:  # for HomeZero the collector waits
        return "pending"


def after(pr, repo, number, head):
    """What Ship does with a commit that nothing holds any more."""
    if repo != REPO:
        return f"{'Mark it ready, then merge' if pr['isDraft'] else 'Merge'} exactly {head} the repo's own way."
    waiting = not pr["isDraft"] and strict(receipt(number)).get("head") == head
    return "The next pass merges it." if waiting else "Mark it ready and queue it."


def ask(repo, number, head, pete):
    """Put a finished PR in front of Duet: any other repo's, or one waiting on a decision of Pete's."""
    record = strict(held(repo, number))
    # Each decision is its own reason, so his yes to one never covers the next.
    why = {f"pete: {pete}": f"Pete decides: {pete}."} if pete else {}
    if not pete:
        reserved(record, head)
    if not setting("rules"):
        if pete:  # kept here, so nothing queues it before he answers
            if record.get("head") != head:
                record = {"head": head, "why": asked(record)}
            save(held(repo, number), {**record, "why": {**record["why"], **why}})
        return ("The merge step is off, so nothing was posted. " +
                ("Leave the draft and ask Pete in the thread." if pete else "Land this commit the repo's own way."))
    git = GitHub(repo)
    pr = git.read(number)
    if pr["state"] != "OPEN" or pr["headRefOid"] != head:
        raise ValueError("closed, or its head on GitHub isn't that commit")
    if pr["isDraft"] and not pete:
        raise ValueError("still a draft")
    files = git.files(number)
    if repo != REPO:
        why["repo"] = "This repo has no automatic merge." + (
            "" if pr["commits"]["nodes"][0]["commit"]["statusCheckRollup"]
            else NO_RUN)
    why.update(rules.reasons(files, checks(repo, pr, record if record.get("head") == head else {})))
    if weigh(git, number, head, files, why, True):
        record = strict(held(repo, number))
        return "\n".join([f"With Duet: {repo}#{number} at {head}", *record["why"].values(),
                          *(f"The judge: {line}" for line in record.get("judge", []))])
    return "Already cleared. " + after(pr, repo, number, head)


def clear(repo, number, head, by, pete, question=None):
    record = strict(held(repo, number))
    if record.get("head") != head:
        raise ValueError("nothing is held at that commit")
    if not by and not pete:
        raise ValueError("say who cleared it in --by, or give Pete's own words in --pete")
    if pete and f"pete: {question}" not in record["why"]:
        raise ValueError("say which question he answered, exactly as asked, in --question: "
                         + " ".join(text for code, text in record["why"].items() if code.startswith("pete")))
    if repo != REPO and setting("rules") and "repo" not in record["why"]:
        raise ValueError("asked while the merge step was off. Run the same queue --pete again, so Duet sees it too")
    git = GitHub(repo)
    pr = git.read(number)
    if pr["state"] != "OPEN" or pr["headRefOid"] != head:
        raise ValueError("closed, or a newer commit was pushed")
    if BLOCKED & {item["name"].lower() for item in pr["labels"]["nodes"]}:
        raise ValueError("a label on the PR says to hold it")
    build = checks(repo, pr, record)
    record["why"] = {**{code: text for code, text in record["why"].items() if code != "build"},
                     **({"build": rules.BUILD[build] + "."} if build else {})}
    grant(repo, number, record, by, {f"pete: {question}": pete} if pete else None)
    left = still_open(record)
    if left:
        return "\n".join(["Not cleared yet. Still open:", *(record["why"][code] for code in sorted(left)),
                          *(["Only a passing check settles the check. Then " + (
                              "run the same clear again.")]
                            if "build" in left else []),
                          *(["Pete's question needs his own words, in --pete and --question."]
                            if any(code.startswith("pete") for code in left) else []),
                          *(["The rest needs Duet to say it can merge, in --by."]
                            if any(code != "build" and not code.startswith("pete") for code in left) else [])])
    unlabel(git, number, record)
    return "Cleared. " + after(pr, repo, number, head)


def replay(git, numbers):
    """Read-only. What the rules would have said about each past merge, at the moment it merged."""
    after, past = "", []
    while True:
        page = git.query("pullRequests(first:20,states:MERGED,orderBy:{field:CREATED_AT,direction:ASC}" + after +
                         "){pageInfo{hasNextPage endCursor} nodes{number mergedAt commits(last:1){nodes{commit{"
                         "statusCheckRollup{contexts(first:100){nodes{... on CheckRun{name conclusion completedAt "
                         "checkSuite{app{slug}}} ... on StatusContext{context state createdAt}}}}}}}}}")["pullRequests"]
        past += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = f',after:"{page["pageInfo"]["endCursor"]}"'
    print("| PR | Verdict | Size and paths alone | Why |\n| --- | --- | --- | --- |")
    past = [p for p in past if not numbers or p["number"] in numbers]
    with ThreadPoolExecutor(6) as pool:
        changes = list(pool.map(lambda p: git.files(p["number"]), past))
    for p, files in zip(past, changes):
        why = rules.reasons(files, build_then(p, files, git.repo))
        alone = set(why) - {"build", "no-build"}
        print(f"| {p['number']} | {'to Duet' if why else 'would merge'} | {'to Duet' if alone else 'would merge'} | "
              f"{' '.join(why.values()) or 'Every rule passed.'} |")


def build_then(p, files, repo):
    """How the build stood when the PR merged. A result that came later counts as unfinished."""
    ran = (p["commits"]["nodes"][0]["commit"]["statusCheckRollup"] or {"contexts": {"nodes": []}})["contexts"]["nodes"]
    in_time = [r for r in ran if (r.get("completedAt") or r.get("createdAt") or "9") <= p["mergedAt"]]
    if any((r.get("conclusion") or r.get("state")) != "SUCCESS" for r in in_time):
        return "failed"
    if len(in_time) < len(ran):
        return "late"
    if repo == REPO and not outside_ci(files) and not any(
            r.get("name") == CI and (r["checkSuite"]["app"] or {}).get("slug") == "cloudflare-workers-and-pages"
            for r in ran):
        return "missing"


def reconcile():
    """Non-destructive. Never ask Git to prune or remove even an empty checkout."""
    projects = Path.home() / "Projects"
    findings = []
    registered = set()
    for repo in sorted(projects.iterdir()):
        if repo.is_symlink() or not (repo / ".git").is_dir():
            continue
        try:
            rows = command("git", "-C", str(repo), "worktree", "list", "--porcelain", "-z")
            for row in rows.split("\0\0")[1:]:
                fields = dict(item.partition(" ")[::2] for item in row.split("\0"))
                if "worktree" not in fields:
                    continue
                path = Path(fields["worktree"])
                registered.add(path)
                branch = fields.get("branch", "").removeprefix("refs/heads/")
                if branch.startswith(("local/", "chore/daily-release-train")):
                    continue
                if not path.is_dir() or "prunable" in fields:
                    findings.append(f"Missing checkout: {path}")
                    continue
                if not branch or "locked" in fields:
                    continue
                git = ("git", "--no-optional-locks", "-C", str(path))
                marker = path / ".ship-stage"
                if marker.exists():
                    if now().timestamp() - marker.stat().st_mtime > 7*86400:
                        findings.append(f"Idle marker over seven days, preserve: {path}")
                    continue
                base = "origin/main" if "origin" in command(*git, "remote").splitlines() else "main"
                if subprocess.run([*git, "rev-parse", "--verify", "--quiet", base], stdout=subprocess.DEVNULL, timeout=10).returncode:
                    continue
                if command(*git, "status", "--porcelain"):
                    continue
                ahead = command(*git, "rev-list", "--cherry-pick", "--right-only",
                                f"{base}...HEAD", "--max-count=1")
                tree = command(*git, "rev-parse", "HEAD^{tree}")
                if not ahead or tree in command(*git, "log", "-100", "--format=%T", base).splitlines():
                    findings.append(f"Clean, possibly integrated, verify ownership in T3: {path}")
        except (OSError, subprocess.SubprocessError):
            findings.append(f"Inspection incomplete: {repo}")
    for root in (Path.home()/".t3/worktrees", projects/".worktrees"):
        for path in root.glob("*/*"):
            if path.is_dir() and path not in registered:
                findings.append(f"Unmatched folder, check project location: {path}")
    temp = projects/"hz/.worktrees"
    for path in temp.glob("*"):
        if path.name.startswith(("release-qa-", "collector-pr-")) and now().timestamp()-path.stat().st_mtime > 86400:
            findings.append(f"Old temporary folder: {path}")
    return findings


def notify(text):
    script = 'on run argv\ndisplay notification (item 1 of argv) with title "Ship collector"\nend run'
    try:
        command("osascript", "-e", script, text)
        return True
    except (OSError, subprocess.SubprocessError) as exc:
        print("notification failed", type(exc).__name__, file=sys.stderr)
        return False  # the next pass tries again


def load(path):
    """A report. A damaged one starts over rather than stopping every pass."""
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def older(stamp, seconds):
    return (now() - dt.datetime.fromisoformat(stamp)).total_seconds() > seconds


def stale(path, seconds):
    checked = load(path).get("checked")
    return not checked or older(checked, seconds)


def catch_up():
    """Start the 6am release if T3 slept through it. T3 itself waits for the next morning."""
    db = sqlite3.connect(f"file:{T3_DB}?mode=ro", uri=True, timeout=10)
    try:
        row = db.execute("select enabled, last_run_error, next_run_at, updated_at, thread_id "
                         "from scheduled_tasks where task_id = ?", (TRAIN,)).fetchone()
    finally:
        db.close()
    if not row:
        raise LookupError("no release schedule in T3")
    enabled, error, upcoming, updated, thread = row
    # T3 keeps an old "Missed" through edits and pauses, so it only counts when the run that was
    # due at the last pass has gone by and T3 wrote after it. Saved last, so a failure is tried again.
    state = ROOT / "release.json"
    due = load(state).get("next")
    if enabled and due and older(due, 0):
        if not upcoming or older(upcoming, 0):
            return  # T3 hasn't dealt with it yet
        missed = dt.datetime.fromisoformat(due)
        if (error or "").startswith("Missed") and dt.datetime.fromisoformat(updated) >= missed:
            found = json.loads(command(str(T3), "thread", "show", thread, "--json"))["thread"]
            # shortcut: anything in that thread since the missed time counts as today's release.
            # Read its runs instead if other work ever happens there.
            if dt.datetime.fromisoformat(found["updatedAt"]) < missed:
                if found["pendingRequestCount"] or found["activeRunId"]:
                    raise RuntimeError("the release thread is busy or waiting for an answer")
                command(str(T3), "thread", "send", thread, CATCH_UP)
                print("release started, T3 missed", due)
    save(state, {"next": upcoming if enabled else None})


def run(connect):
    report = ROOT / "status.json"
    before = load(report)
    last, known = before.get("results", {}), before.get("seen", {})
    try:
        results = {str(n): status for n, status in collect(connect(), True).items()}
        seen = {}
    except Exception as exc:
        print("queue", type(exc).__name__, exc, file=sys.stderr)
        results, seen = {"queue": "unavailable"}, dict(known)
    # Not while GitHub is out of reach, or in a pass that merged, so main's build can finish first.
    if "queue" not in results and not any(s.startswith(("merged ", NO_ANSWER)) for s in results.values()):
        try:
            catch_up()
        except Exception as exc:
            print("release", type(exc).__name__, exc, file=sys.stderr)
            results["release"] = "catch-up failed"
    for n, status in results.items():
        if status.startswith("merged "):
            continue
        item = seen[n] = known.get(n) or {"since": now().isoformat(), "told": []}
        # A problem twice in a row, so a dropped connection stays quiet. Or anything still
        # unmerged after two hours, however often its reason changed.
        lasting = status not in WAITING and last.get(n) == status
        late = "stuck" not in item["told"] and older(item["since"], STUCK)
        if status not in item["told"] and (lasting or late):
            name = f"HomeZero {n}" if n in ("queue", "release") else f"HomeZero PR {n}"
            if notify(f"{name}: {'stuck, ' if late else ''}{status}"):
                item["told"] += [status, "stuck"] if late else [status]
    save(report, {"checked": now().isoformat(), "results": results, "seen": seen})
    audit = ROOT / "worktrees.json"
    if stale(audit, 86400):
        findings = reconcile()
        new = set(findings) - set(load(audit).get("review", []))
        if not new or notify(f"{len(new)} new leftover worktrees to look at. Ask Ship for status."):
            save(audit, {"checked": now().isoformat(), "review": findings})
    return results


def words(text):
    if not re.search(r"\w", text):
        raise argparse.ArgumentTypeError("expected words")
    return text.strip()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["queue", "hold", "clear", "collect", "audit", "status", "set", "replay"])
    parser.add_argument("rest", nargs="*", help="PR and full SHA, or a setting and on/off")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--repo", default=REPO)
    parser.add_argument("--pete", type=words, help="queue: what he must decide. clear: his exact answer")
    parser.add_argument("--question", type=words, help="clear: the question --pete answers")
    parser.add_argument("--by", type=words, help="clear: who said it can merge")
    args = parser.parse_args()
    if args.action == "replay":
        replay(GitHub(args.repo), [int(n) for n in args.rest])
        return
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.action == "status":
        for filename in ("status.json", "worktrees.json"):
            report = ROOT / filename
            if stale(report, 3600 if filename == "status.json" else 90000):
                print("STALE or missing:", filename)
            if report.exists():
                print(report.read_text())
        for name, meaning in SETTINGS.items():
            print(f"{name}: {'on' if setting(name) else 'off'} ({meaning})")
        for path in sorted((ROOT / "held").glob("*.json")):
            record = strict(path)
            if still_open(record):
                print(path.stem, record["head"], *record["why"].values(), sep="\n  ")
        return
    if args.action == "audit":
        print(json.dumps(reconcile(), indent=2))
        return
    with (ROOT/"lock").open("a") as lock:
        # Queueing waits its turn. A second collector leaves.
        editing = args.action in ("queue", "hold", "clear", "set")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if editing else fcntl.LOCK_NB))
        except BlockingIOError:
            print("busy, next pass will do it", file=sys.stderr)
            return
        if args.action == "set":
            name, value = (args.rest + ["", ""])[:2]
            if name not in SETTINGS or value not in ("on", "off"):
                parser.error(f"expected one of {', '.join(SETTINGS)}, then on or off")
            save(ROOT / "settings.json", {**strict(ROOT / "settings.json"), name: value == "on"})
            print(f"{name} is {value}. On means: {SETTINGS[name]}.")
        elif editing:
            number, head = (args.rest + ["", ""])[:2]
            if not re.fullmatch("[1-9][0-9]*", number):
                parser.error("expected a PR number")
            if args.action != "hold" and not re.fullmatch("[0-9a-f]{40}", head):
                parser.error("expected the full reviewed commit SHA")
            if not re.fullmatch(r"peteknowsai/[\w.-]+", args.repo):
                parser.error("expected --repo peteknowsai/NAME")
            number = int(number)
            if args.action == "hold":
                print(hold(number))
            elif args.action == "clear":
                print(clear(args.repo, number, head, args.by, args.pete, args.question))
            elif args.repo != REPO or args.pete:
                print(ask(args.repo, number, head, args.pete))
            else:
                print(enqueue(GitHub(), number, head))
        else:
            results = run(GitHub) if args.apply else collect(GitHub(), False)
            if results:
                print(json.dumps(results))


if __name__ == "__main__":
    main()
