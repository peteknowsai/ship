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
import tempfile
import urllib.request

ROOT = Path.home() / ".ship" / "collector"
REPO = "peteknowsai/hz"
READY = "ready-to-ship"
CI = "Workers Builds: homezero-site-ci"
NO_CI = "missing HomeZero CI"
# Normal on the way to a merge. Anything else is a problem Pete hears about.
WAITING = {"checks pending", NO_CI, "missing or incomplete checks", "merge blocked or pending",
           "state changed during checks", "updating from main"}
STUCK = 2 * 3600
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


def check(p, head, docs=False):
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
    if not verified and not docs:
        return NO_CI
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


def docs_only(git, number):
    """HomeZero's CI skips these paths, so its check never appears on such a PR."""
    files = git.api(f"/pulls/{number}/files?per_page=100")
    names = [n for f in files for n in (f["filename"], f.get("previous_filename")) if n]
    return 0 < len(files) < 100 and all(
        n.endswith(".md") or n.startswith("homezero/docs/") for n in names)


def our_update(git, pr, saved):
    """The new head is only GitHub's clean merge of main into the approved head."""
    if not saved.get("updating"):
        return False
    c = git.api("/commits/" + pr["headRefOid"])
    parents = [x["sha"] for x in c["parents"]]
    return (len(parents) == 2 and parents[0] == saved["head"]
            and (c["committer"] or {}).get("login") == "web-flow"
            and c["commit"]["verification"]["verified"] is True
            and git.api(f"/compare/{parents[1]}...main?per_page=1")["status"] in ("ahead", "identical"))


def process(git, number, apply):
    path = receipt(number)
    saved = json.loads(path.read_text()) if path.exists() else {}
    pr = git.read(number)
    if saved and pr["headRefOid"] != saved["head"] and our_update(git, pr, saved):
        saved = {"head": pr["headRefOid"], "time": now().isoformat()}
        if apply:
            save(path, saved)
    head = saved.get("head")
    reason = check(pr, head)
    docs = reason == NO_CI and docs_only(git, number)
    if docs:
        reason = check(pr, head, docs)
    if reason:
        if apply and reason == "remote CI failure":
            return reason + ". Advisory only: " + triage(pr)
        waited = saved and now() - dt.datetime.fromisoformat(saved["time"])
        if reason in WAITING and waited and waited.total_seconds() > STUCK:
            return "stuck: " + reason
        return reason
    base = pr["baseRefOid"]
    compare = git.api(f"/compare/{base}...{head}?per_page=1")
    if compare["behind_by"]:
        if apply:
            # Flag first: a crash after the call must still recognise GitHub's merge commit.
            save(path, {"head": head, "time": now().isoformat(), "updating": True})
            git.api(f"/pulls/{number}/update-branch", {"expected_head_sha": head}, "PUT")
        return "updating from main"
    if compare["status"] != "ahead":
        return "nothing to merge"
    if not apply:
        return "would merge"
    final = git.read(number)
    if (check(final, head, docs) or final["baseRefOid"] != base
            or final["headRefName"] != pr["headRefName"]):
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


def hold(number):
    receipt(number).unlink(missing_ok=True)
    return "Approval withdrawn. Remove ready-to-ship and check the PR did not already merge."


def approve(git, number, head):
    p = git.read(number)
    reason = eligibility(p, head)
    if reason:
        raise ValueError(reason)
    save(receipt(number), {"head": head, "time": now().isoformat()})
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
    except (OSError, subprocess.SubprocessError):
        pass  # status.json still holds it


def fast_forward():
    """Keep Pete's HomeZero checkout current, only when that loses nothing."""
    git = ("git", "-C", str(Path.home() / "Projects/hz"))
    try:
        if (command(*git, "branch", "--show-current") == "main"
                and not command(*git, "status", "--porcelain", "--untracked-files=no")):
            command(*git, "fetch", "--quiet", "origin")
            command(*git, "merge", "--quiet", "--ff-only", "origin/main")
    except (OSError, subprocess.SubprocessError):
        pass


def load(path):
    return json.loads(path.read_text()) if path.exists() else {}


def run(connect):
    report = ROOT / "status.json"
    before = load(report)
    try:
        results = {str(n): status for n, status in collect(connect(), True).items()}
    except Exception as exc:
        results = {"queue": f"unavailable ({type(exc).__name__})"}
    if any(status.startswith("merged ") for status in results.values()):
        fast_forward()
    problems = {n: s for n, s in results.items() if s not in WAITING and not s.startswith("merged ")}
    told = {n: s for n, s in before.get("told", {}).items() if problems.get(n) == s}
    for n, status in problems.items():
        # Twice in a row, so a dropped connection stays quiet.
        if told.get(n) != status and before.get("results", {}).get(n) == status:
            notify(("HomeZero queue " if n == "queue" else f"HomeZero PR {n}: ") + status)
            told[n] = status
    save(report, {"checked": now().isoformat(), "results": results, "told": told})
    audit = ROOT / "worktrees.json"
    if not audit.exists() or now().timestamp() - audit.stat().st_mtime >= 86400:
        findings = reconcile()
        new = set(findings) - set(load(audit).get("review", []))
        save(audit, {"checked": now().isoformat(), "review": findings})
        if new:
            notify(f"{len(new)} more leftover worktrees to look at. Ask Ship for status.")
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
        # An approval waits its turn. A second collector leaves.
        editing = args.action in ("queue", "hold")
        fcntl.flock(lock, fcntl.LOCK_EX | (0 if editing else fcntl.LOCK_NB))
        if editing:
            if not args.number or args.number < 1:
                parser.error("expected a PR number")
            if args.action == "queue" and not re.fullmatch("[0-9a-f]{40}", args.head or ""):
                parser.error("expected the full reviewed commit SHA")
            print(hold(args.number) if args.action == "hold" else approve(GitHub(), args.number, args.head))
        else:
            results = run(GitHub) if args.apply else collect(GitHub(), False)
            if results:
                print(json.dumps(results))


if __name__ == "__main__":
    main()
