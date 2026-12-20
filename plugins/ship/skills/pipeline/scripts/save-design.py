#!/usr/bin/env python3
"""Archive a rendered PNG and its spoken description outside the task checkout."""
import argparse
import os
from pathlib import Path
import re
import sys
import tempfile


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
    import base64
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
    args = parser.parse_args()
    try:
        print(*save(Path.home() / ".ship" / "designs", **vars(args),
                    description=sys.stdin.read()), sep="\n")
    except (OSError, ValueError) as error:
        parser.error(str(error))
