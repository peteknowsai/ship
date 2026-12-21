#!/usr/bin/env python3
"""HomeZero's single-host queue. Only --apply can merge. No PR code runs here."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path.home() / ".ship" / "collector"
REPO = "peteknowsai/hz"
READY = "ready-to-ship"
CI = "Workers Builds: homezero-site-ci"
PR_FIELDS = """
  number state isDraft baseRefName baseRefOid headRefName headRefOid
  headRepository { nameWithOwner } mergeable mergeStateStatus reviewDecision
  autoMergeRequest { enabledAt }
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
    def __init__(self):
        token = command("gh", "auth", "token", "--hostname", "github.com")
        self.headers = {"Authorization": "Bearer " + token}

    def query(self, fields):
        query = '{repository(owner:"peteknowsai",name:"hz") {' + fields + '}}'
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
        return request("https://api.github.com/repos/" + REPO + path, self.headers, data, method)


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
        return "missing local approval"
    if p["headRefOid"] != head:
        return "head changed since approval"
    if p["autoMergeRequest"]:
        return "another merge is scheduled"
    labels = {item["name"] for item in p["labels"]["nodes"]}
    if (READY not in labels or p["labels"]["pageInfo"]["hasNextPage"]
            or labels.intersection({"ci-failed", "needs-rebase", "hold", "do-not-merge"})):
        return "queue label missing or blocked"
    return None


def check(p, head):
    reason = eligibility(p, head)
    if reason:
        return reason
    if p["reviewDecision"] not in (None, "APPROVED"):
        return "review required"
    if p["mergeable"] == "CONFLICTING":
        return "needs rebase"
    commit = p["commits"]["nodes"][0]["commit"]
    if commit["oid"] != head:
        return "check SHA mismatch"
    rollup = commit["statusCheckRollup"]
    if not rollup or rollup["contexts"]["pageInfo"]["hasNextPage"]:
        return "missing or incomplete checks"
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
    if not verified:
        return "missing HomeZero CI"
    if p["mergeable"] != "MERGEABLE" or p["mergeStateStatus"] != "CLEAN":
        return "merge blocked or pending"
    return None


def advise(facts):
    # Only fixed categories leave the host. Never send logs, repository names or PR text.
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        name = command("gcloud", "services", "api-keys", "list",
                       "--project=gen-lang-client-0290406764",
                       "--filter=displayName=homezero-place-decision", "--format=value(name)")
        if not name or "\n" in name:
            raise ValueError("missing key")
        key = command("gcloud", "services", "api-keys", "get-key-string", name,
                      "--format=value(keyString)")
    choices = {"infrastructure": "Check provider health or runner availability",
               "code": "Investigate a reproducible test or build regression",
               "unknown": "Insufficient evidence. Inspect failed checks"}
    data = {"model": "gemini-decision-2", "input": json.dumps(facts),
            "questions": {"triage": {"type": "choice", "criteria": choices,
                "instructions": "Classify CI failure from these signals. Choose unknown when unclear."}}}
    result = request("https://generativelanguage.googleapis.com/v1beta/decisions",
                     {"x-goog-api-key": key}, data)
    answer = result["answers"]["triage"]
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
    return ROOT / "approvals" / f"{number}.json"


def process(git, number, apply):
    path = receipt(number)
    head = json.loads(path.read_text())["head"] if path.exists() else None
    pr = git.read(number)
    reason = check(pr, head)
    if reason:
        if apply and reason == "remote CI failure":
            return reason + ". Advisory only: " + triage(pr)
        return reason
    base = pr["baseRefOid"]
    compare = git.api(f"/compare/{base}...{head}?per_page=1")
    if compare["status"] != "ahead" or compare["behind_by"] != 0:
        return "needs rebase and new approval"
    if not apply:
        return "would merge"
    final = git.read(number)
    if check(final, head) or final["baseRefOid"] != base or final["headRefName"] != pr["headRefName"]:
        return "state changed during checks"
    merged = git.api(f"/pulls/{number}/merge", {"sha": head, "merge_method": "squash"}, "PUT")
    if merged.get("merged") is not True or not merged.get("sha"):
        return "merge refused"
    path.unlink()
    return "merged " + merged["sha"]


def collect(git, apply):
    results = {}
    for number in git.queued():
        try:
            status = process(git, number, apply)
        except Exception as exc:
            status = f"check or merge failed ({type(exc).__name__})"
        results[number] = status
        if status.startswith("merged "):
            break  # the next head needs the new base
    return results


def approval(git, action, number, head):
    path = receipt(number)
    if action == "hold":
        if path.exists() and json.loads(path.read_text())["head"] != head:
            raise ValueError("different approved head")
        path.unlink(missing_ok=True)
        return "Local approval withdrawn. Remove ready-to-ship and verify the PR state."
    p = git.read(number)
    reason = eligibility(p, head)
    if reason:
        raise ValueError(reason)
    save(path, {"head": head, "time": now().isoformat()})
    return f"Queued {REPO}#{number} at {head}"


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
                if branch.startswith(("local/", "chore/run-pr-collector", "chore/daily-release-train")):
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


def run(git):
    report = ROOT / "status.json"
    try:
        results = collect(git, True)
    except Exception as exc:
        results = {"queue": f"unavailable ({type(exc).__name__})"}
    save(report, {"checked": now().isoformat(), "results": results})
    audit = ROOT / "worktrees.json"
    if not audit.exists() or now().timestamp() - audit.stat().st_mtime >= 86400:
        save(audit, {"checked": now().isoformat(), "review": reconcile()})
    return results


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["queue", "hold", "collect", "audit", "status"])
    parser.add_argument("number", type=int, nargs="?")
    parser.add_argument("head", nargs="?")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.action == "status":
        for filename in ("status.json", "worktrees.json"):
            report = ROOT / filename
            limit = 3600 if filename == "status.json" else 90000
            if not report.exists() or now().timestamp() - report.stat().st_mtime > limit:
                print("STALE or missing:", filename)
            if report.exists():
                print(report.read_text())
        return
    if args.action == "audit":
        print(json.dumps(reconcile(), indent=2))
        return
    with (ROOT/"lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.action in ("queue", "hold"):
            if not args.number or args.number < 1 or not re.fullmatch("[0-9a-f]{40}", args.head or ""):
                parser.error("expected PR number and full reviewed commit SHA")
            print(approval(None if args.action=="hold" else GitHub(), args.action, args.number, args.head))
        elif args.apply:
            try:
                results = run(GitHub())
            except Exception as exc:
                save(ROOT/"error.json", {"checked":now().isoformat(),"error":type(exc).__name__})
                raise
            (ROOT/"error.json").unlink(missing_ok=True)
            if results:
                print(json.dumps(results))
        else:
            print(json.dumps(collect(GitHub(), False)))


if __name__ == "__main__":
    main()
