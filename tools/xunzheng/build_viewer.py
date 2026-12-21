"""Assemble the private, static first-trial viewer outside the source checkout."""
import argparse
from base64 import b64encode
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
# The old local viewer has additional, private hand-written review commentary.
# Only its two exact data files are reusable. Never run scripts from that folder.
LOCAL_DATA = {
    "data.js": "c3f373ed6851bc1add9a7e115867908677ff4ff4c0e301293169da7c86bb2d98",
    "live-events.js": "177db76799c05dc42386901055197326f8c85f0481bfcd0ce8e93fa6b1a9d1ba",
}


def check_output(path):
    target = path.expanduser().resolve()
    if target.exists():
        raise FileExistsError("Choose a new output directory")
    if ROOT in target.parents or any((p / ".git").exists() for p in target.parents):
        raise ValueError("Keep private viewer files outside Git checkouts")
    return target


def bundle(folder):
    hashes = []

    def asset(match):
        data = b64encode((ROOT / match[1]).read_bytes()).decode("ascii")
        return f'url("data:image/png;base64,{data}")'

    def css(match):
        code = (ROOT / match[1]).read_text("utf-8")
        if "</style" in code.lower():
            raise ValueError("Unexpected end tag in stylesheet")
        return "<style>" + re.sub(r'url\("(art/[\w.-]+)"\)', asset, code) + "</style>"

    def script(match):
        name = match[1]
        code = ((folder if name in LOCAL_DATA else ROOT) / name).read_text("utf-8")
        if "</script" in code.lower():
            raise ValueError("Unexpected end tag in script")
        digest = b64encode(hashlib.sha256(code.encode()).digest()).decode("ascii")
        hashes.append(f"'sha256-{digest}'")
        return "<script>" + code + "</script>"

    doc = (ROOT / "index.html").read_text("utf-8")
    doc = re.sub(r'<link rel="stylesheet" href="([\w.-]+)">', css, doc)
    doc = re.sub(r'<script src="([\w.-]+)"></script>', script, doc)
    doc = doc.replace("script-src 'self';", "script-src " + " ".join(hashes) + ";")
    doc = doc.replace("img-src 'self' data:", "img-src data:")
    if (len(hashes) != 12 or doc.count("data:image/png;base64,") != 3 or
            "<script src=" in doc or 'url("art/' in doc or "connect-src 'none'" not in doc):
        raise ValueError("Incomplete offline bundle")
    (folder / "Xunzheng.html").write_bytes(doc.encode())


def build(output, evidence=None, viewer=None):
    target = check_output(output)
    if (evidence is None) == (viewer is None):
        raise ValueError("Choose one local input")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        folder = Path(work) / "viewer"
        folder.mkdir(mode=0o700)
        if evidence is not None:
            for tool in ("export.py", "live_export.py"):
                subprocess.run([sys.executable, "-B", str(ROOT / tool), str(evidence.resolve()),
                                str(folder)], check=True)
        else:
            for name, digest in LOCAL_DATA.items():
                data = (viewer / name).read_text("utf-8").encode()
                if hashlib.sha256(data).hexdigest() != digest:
                    raise ValueError(f"Unknown original viewer file: {name}")
                (folder / name).write_bytes(data)
        bundle(folder)
        for name in ("live_server.py", "Start-Live.cmd", "live-model.js", "verify-flows.cjs",
                     "verify-live.cjs", "verify-mobile.cjs"):
            shutil.copyfile(ROOT / name, folder / name)
        folder.rename(target)
    return target / "Xunzheng.html"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--evidence", type=Path, help="First-trial evidence ZIP")
    source.add_argument("--viewer", type=Path, help="Original private viewer directory")
    parser.add_argument("--output", type=Path, required=True, help="New directory outside any repository")
    args = parser.parse_args()
    try:
        print(build(args.output, args.evidence, args.viewer))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
