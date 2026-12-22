#!/usr/bin/env python3
"""Keep a rendered PNG and its spoken description outside the task checkout, and push both to a
private GitHub repo so Claude Duet, who runs in the cloud, can open them."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

STORE = "peteknowsai/agent-home"  # private, his alone, and Duet can read it


def github(path, data=None, method=None):
    run = subprocess.run(["gh", "api", f"repos/{STORE}{path}"]
                         + (["--input", "-", "--method", method or "POST"] if data else []),
                         input=json.dumps(data) if data else None, capture_output=True, text=True, timeout=60)
    if run.returncode:
        raise OSError(run.stderr.strip() or "gh failed")
    return json.loads(run.stdout)


def push(repo, run, files, api=github):
    """Add the files to refs/designs/<repo>/<run>. It isn't a branch, so nothing builds or clones it."""
    owner = STORE.split("/")[0]
    if (api("")["private"] is not True or api("/invitations") or api("/keys")
            or [who["login"] for who in api("/collaborators?affiliation=all")] != [owner]):
        raise ValueError(f"{STORE} isn't private to {owner} alone")
    ref = f"designs/{repo}/{run}"
    tree = [{"path": f"{repo}/{run}/{f.parent.name}/{f.name}", "mode": "100644", "type": "blob",
             "sha": api("/git/blobs", {"content": base64.b64encode(f.read_bytes()).decode(),
                                       "encoding": "base64"})["sha"]} for f in files]
    for last in (False, True):  # once more if another helper saved to this run meanwhile
        old = next((r["object"]["sha"] for r in api(f"/git/matching-refs/{ref}") if r["ref"] == f"refs/{ref}"), None)
        new = api("/git/trees", {"tree": tree, **({"base_tree": old} if old else {})})["sha"]
        sha = api("/git/commits", {"message": "A design for Claude Duet to look at", "tree": new,
                                   "parents": [old] if old else []})["sha"]
        try:
            if old:
                api(f"/git/refs/{ref}", {"sha": sha, "force": False}, "PATCH")
            else:
                api("/git/refs", {"ref": f"refs/{ref}", "sha": sha})
            break
        except OSError:
            if last:
                raise
    return "\n".join([f"For Duet: repo {STORE}, ref refs/{ref}, commit {sha}", *(f["path"] for f in tree)])


def save(root, repo, run, round_id, frame, source, description):
    for name in (repo, run, round_id, frame):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
            raise ValueError(f"invalid name: {name!r}")
    if not description.strip():
        raise ValueError("supply the plain-text description on stdin")
    folder = root / repo / run / round_id
    png, txt = (folder / f"{frame}.{ext}" for ext in ("png", "txt"))
    data = source.read_bytes()
    if not (data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
            and data.endswith(b"IEND\xaeB\x60\x82")):
        raise ValueError("expected a complete PNG")
    folder.mkdir(parents=True, exist_ok=True)
    # Stage the pair on the destination volume. Links never overwrite a prior round.
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        shot, words = Path(tmp) / "shot", Path(tmp) / "words"
        shot.write_bytes(data)
        words.write_text(description.strip() + "\n", encoding="utf-8")
        os.link(shot, png)
        try:
            os.link(words, txt)
        except OSError:
            png.unlink()
            raise
    return png, txt


def selftest():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        image = root / "test.png"
        image.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
            "AScY42YAAAAASUVORK5CYII="))
        def archive(r, name="A1-390", text="A1 — Test"):
            return save(root, "hz", "test", r, name, image, text)
        png, txt = archive("r1")
        assert png.read_bytes() == image.read_bytes()
        assert txt.read_text(encoding="utf-8") == "A1 — Test\n"
        archive("r2", text="Revised")
        (png.parent / "existing.txt").touch()
        for args in [("r1", "A1-390", "overwrite"), ("r1", "../bad"),
                     ("r1", "B", " "), ("r1", "existing")]:
            try:
                archive(*args)
            except (ValueError, FileExistsError):
                continue
            raise AssertionError(args)
        assert txt.read_text(encoding="utf-8") == "A1 — Test\n"
        assert not (png.parent / "existing.png").exists()
        image.write_bytes(b"truncated")
        try:
            archive("r3")
        except ValueError:
            pass
        else:
            raise AssertionError("accepted invalid screenshot")

        def store(private=True, people=("peteknowsai",), old=(), busy=0, keys=()):
            calls = []

            def api(path, data=None, method=None):
                if data is None:
                    return {"": {"private": private}, "/invitations": [], "/keys": list(keys),
                            "/collaborators?affiliation=all": [{"login": p} for p in people]}.get(path, list(old))
                calls.append((method or "POST", path, data))
                if "/git/refs" in path and len([c for c in calls if "/git/refs" in c[1]]) <= busy:
                    raise OSError("not a fast forward")
                return {"sha": "new"}
            api.calls = calls
            return api
        api = store()
        said = push("hz", "test", (png, txt), api)
        assert "ref refs/designs/hz/test, commit new\nhz/test/r1/A1-390.png\nhz/test/r1/A1-390.txt" in said, said
        assert api.calls[-1] == ("POST", "/git/refs", {"ref": "refs/designs/hz/test", "sha": "new"})
        api = store(old=[{"ref": "refs/designs/hz/test-2", "object": {"sha": "no"}},
                         {"ref": "refs/designs/hz/test", "object": {"sha": "old"}}], busy=1)
        push("hz", "test", (png, txt), api)
        assert api.calls[-1] == ("PATCH", "/git/refs/designs/hz/test", {"sha": "new", "force": False})
        assert api.calls[-2][2]["parents"] == ["old"]
        for api in (store(private=False), store(people=("peteknowsai", "someone")), store(keys=["a"])):
            try:
                push("hz", "test", (png, txt), api)
            except ValueError:
                assert not api.calls, "uploaded before checking"
                continue
            raise AssertionError("pushed to a repo others can see")
    print("save-design selftest: ok")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["--selftest"]:
        selftest()
        sys.exit()
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("repo", "run", "round_id", "frame"):
        parser.add_argument(arg)
    parser.add_argument("source", type=Path)
    parser.add_argument("--local", action="store_true", help="keep it on this Mac")
    args = vars(parser.parse_args())
    local = args.pop("local")
    try:
        saved = save(Path.home() / ".ship" / "designs", **args, description=sys.stdin.read())
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(*saved, sep="\n")
    if local:
        print("NOT PUSHED, as asked, so Duet can't open it.")
        sys.exit()
    try:
        print(push(args["repo"], args["run"], saved))
    except Exception as error:  # the local pair is safe whatever GitHub does
        print(f"NOT PUSHED, so Duet can't open it. The files above are safe. {type(error).__name__}: {error}")
