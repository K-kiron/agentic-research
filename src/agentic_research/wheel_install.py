"""Install reviewed, flat wheels as data. This module also runs under isolated Python 3.10."""

from hashlib import sha256
import re
import stat
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile


_MAX_CONTENT = 1024**3
_MAX_FILES = 30000


def _entry(info):
    name = info.filename
    parts = name.rstrip("/").split("/")
    if (info.orig_filename != name or not name.isascii() or len(name) > 512
            or "\\" in name or ":" in name or any(ord(c) < 32 for c in name)
            or any(not k or k in (".", "..") for k in parts)
            or len(parts) > 24 or parts[0].startswith(".")
            or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG, stat.S_IFDIR)
            or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED) or info.flag_bits & 1
            or parts[0].endswith(".data") or parts[-1].lower().endswith((".pth", ".pyc"))
            or parts[0].split(".")[0] in ("sitecustomize", "usercustomize", "site", "bin")):
        raise ValueError("Unsupported wheel entry")
    return parts


def install(directory, wheels):
    """No build backend, installer hooks, generated entry points or host imports."""
    remaining, entries = _MAX_CONTENT, _MAX_FILES
    for name, (item, path) in wheels.items():
        with ZipFile(path) as archive:
            entries -= len(archive.filelist)
            if entries < 0:
                raise ValueError("Too many wheel files")
            top = set()
            metadata = None
            for info in archive.infolist():
                parts = _entry(info)
                if parts[0] not in top:
                    if (directory / parts[0]).exists():
                        raise ValueError("Wheel collides with another package")
                    top.add(parts[0])
                if info.is_dir():
                    continue
                remaining -= info.file_size
                if remaining < 0:
                    raise ValueError("Unpacked dependencies exceed the installation limit")
                dest = directory.joinpath(*parts)
                dest.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
                h = sha256()
                with archive.open(info) as src, dest.open("xb") as out:
                    while chunk := src.read(1024**2):
                        if out.tell() + len(chunk) > info.file_size:
                            raise ValueError("Wheel entry size mismatch")
                        h.update(chunk)
                        out.write(chunk)
                    if out.tell() != info.file_size:
                        raise ValueError("Truncated wheel")
                if parts[0].endswith(".dist-info"):
                    project, sep, version = parts[0].removesuffix(".dist-info").rpartition("-")
                    if not sep or re.sub(r"[-_.]+", "-", project).lower() != name or version != item["version"]:
                        raise ValueError("Unexpected distribution metadata")
                    if parts[1:] == ["METADATA"]:
                        metadata = h.hexdigest()
            if metadata != item["metadata_sha256"]:
                raise ValueError("Wheel metadata differs from the reviewed release")
