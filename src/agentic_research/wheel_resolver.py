"""Resolve public PyPI wheels for the offline Ubuntu worker using metadata only."""

from collections import deque
from email.parser import BytesHeaderParser
from hashlib import sha256
from http.client import HTTPException
from itertools import chain
import json
import re
from time import monotonic
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from packaging.licenses import canonicalize_license_expression
from packaging.markers import UndefinedComparison, UndefinedEnvironmentName
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from . import linux_environment as linux

_MAX_NEW = 12
_MAX_BYTES = 512 * 1024**2
_PYTHON = "3.10.12"
_TARGET = dict(python_version="3.10", python_full_version=_PYTHON, implementation_version=_PYTHON,
               implementation_name="cpython", os_name="posix", platform_machine="x86_64",
               platform_system="Linux", platform_python_implementation="CPython", sys_platform="linux")
_PLATFORMS = [f"manylinux_2_{v}_x86_64" for v in range(35, 4, -1)]
_PLATFORMS.extend(["manylinux2014_x86_64", "manylinux2010_x86_64", "manylinux1_x86_64"])
_TAGS = {tag: i for i, tag in enumerate(chain(
    cpython_tags((3, 10), ["cp310"], _PLATFORMS), compatible_tags((3, 10), "cp310", _PLATFORMS)))}
_WHEEL = re.compile(r"https://files\.pythonhosted\.org/packages/[0-9a-f]{2}/[0-9a-f]{2}/"
                    r"[0-9a-f]{60}/([a-zA-Z0-9][a-zA-Z0-9_.-]{1,190}\.whl)")
_FIELDS = {"version", "bytes", "sha256", "url", "metadata_sha256", "requires", "constraints", "license", "source"}


def _name(text):
    if not isinstance(text, str) or not text.isascii() or len(text) > 96 or text != text.strip():
        raise ValueError("Invalid distribution name")
    return canonicalize_name(text, validate=True)


def _roots(requests):
    if not isinstance(requests, list) or len(requests) > 12:
        raise ValueError("Expected up to twelve package names")
    roots = {}
    for item in requests:
        if not isinstance(item, str) or len(item) > 150:
            raise ValueError("Expected package name or exact version")
        package, pin, value = item.partition("==")
        name = _name(package)
        if name in roots or pin and not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*(?:\.post[0-9]+)?", value):
            raise ValueError("Duplicate package or unsupported version pin")
        roots[name] = SpecifierSet(pin + value)
    return roots


def names(requests):
    """Return normalized direct distribution names without performing any I/O."""
    return sorted(_roots(requests))


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("Unexpected PyPI redirect")


def _read(url, deadline):
    index = url.startswith("https://pypi.org/simple/")
    limit = (4 if index else 1) * 1024**2
    headers = {"Accept": "application/vnd.pypi.simple.v1+json"} if index else {}
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    try:
        if monotonic() >= deadline:
            raise ValueError("PyPI discovery deadline reached")
        with opener.open(Request(url, headers=headers), timeout=15) as response:
            if response.status != 200 or response.geturl() != url:
                raise ValueError("Unexpected PyPI response")
            data = bytearray()
            while chunk := response.read1(65536):
                if len(data) + len(chunk) > limit or monotonic() >= deadline:
                    raise ValueError("PyPI metadata exceeded limits")
                data.extend(chunk)
            return bytes(data)
    except (OSError, HTTPException):
        raise ValueError("Public PyPI metadata unavailable") from None


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _identity(name, entry):
    url = entry["url"]
    match = _WHEEL.fullmatch(url) if isinstance(url, str) else None
    if (not match or match[1].count(".") > 24 or type(entry["bytes"]) is not int
            or not 0 < entry["bytes"] <= 128 * 1024**2
            or not _digest(entry["sha256"]) or not _digest(entry["metadata_sha256"])):
        raise ValueError("Invalid PyPI wheel identity")
    package, version, _, tags = parse_wheel_filename(match[1])
    if package != name or version.is_prerelease or version.local or not tags.intersection(_TAGS):
        raise ValueError("Expected a stable compatible wheel")
    return version, min(_TAGS[t] for t in tags if t in _TAGS)


def _wheel(name, spec, deadline):
    index = json.loads(_read(f"https://pypi.org/simple/{name}/", deadline))
    if (not isinstance(index, dict) or _name(index.get("name")) != name
            or not isinstance(index.get("files"), list) or len(index["files"]) > 6000):
        raise ValueError("Invalid or oversized PyPI project")
    choices = []
    for f in index["files"]:
        # No sdist fallback. Require the hash of this exact wheel's PEP 658 sidecar.
        if not isinstance(f, dict) or f.get("yanked", False) is not False:
            continue
        try:
            entry = dict(url=f["url"], bytes=f["size"], sha256=f["hashes"]["sha256"],
                         metadata_sha256=f["core-metadata"]["sha256"])
            version, rank = _identity(name, entry)
            if (entry["url"].rsplit("/", 1)[1] != f["filename"] or version not in spec
                    or _PYTHON not in SpecifierSet(f.get("requires-python") or "")):
                continue
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        entry.update(version=str(version), source=f"https://pypi.org/project/{name}/{version}/")
        choices.append((version, -rank, entry))
    if not choices:
        raise ValueError(f"No compatible verified wheel for {name}")
    return max(choices, key=lambda c: (c[0], c[1], c[2]["url"]))[2]


def _license(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 160 or "licenseref" in value.lower():
        raise ValueError("Missing or unsupported wheel license")
    return canonicalize_license_expression(value)


def _metadata(name, entry, deadline):
    data = _read(entry["url"] + ".metadata", deadline)
    if sha256(data).hexdigest() != entry["metadata_sha256"]:
        raise ValueError("Wheel metadata hash mismatch")
    headers = BytesHeaderParser().parsebytes(data)
    if (headers.defects or any(len(headers.get_all(key, [])) > 1 for key in
                               ("Name", "Version", "Requires-Python", "License", "License-Expression"))
            or _name(headers.get("Name")) != name or Version(headers.get("Version", "")) != Version(entry["version"])
            or _PYTHON not in SpecifierSet(headers.get("Requires-Python", ""))):
        raise ValueError("Inconsistent wheel metadata")
    if "License-Expression" in headers and "License" in headers:
        raise ValueError("Conflicting wheel license fields")
    license_id = headers.get("License-Expression")
    if license_id is None:
        raw = headers.get("License")
        classifiers = [s for s in headers.get_all("Classifier", []) if s.startswith("License ::")]
        if not raw and classifiers == ["License :: OSI Approved :: MIT License"]:
            raw = "MIT"
        license_id = {"MIT License": "MIT", "Apache 2.0": "Apache-2.0"}.get(raw, raw)
    entry["license"] = _license(license_id)
    constraints = {}
    requirements = headers.get_all("Requires-Dist", [])
    if len(requirements) > 256:
        raise ValueError("Too many wheel dependencies")
    for text in requirements:
        if not isinstance(text, str) or len(text) > 512:
            raise ValueError("Malformed wheel dependency")
        req = Requirement(text)
        if req.marker:
            if "platform_release" in str(req.marker) or "platform_version" in str(req.marker):
                raise ValueError("Kernel-dependent requirements unavailable")
            if not req.marker.evaluate(_TARGET):
                continue
        if req.url or req.extras:
            raise ValueError("Unsupported dependency URL or extra")
        dep = _name(req.name)
        constraints[dep] = constraints.get(dep, SpecifierSet()) & req.specifier
    entry.update(requires=sorted(constraints), constraints={k: str(v) for k, v in constraints.items()})


def resolve(requests):
    """Select newest compatible stable wheels. Reject conflicts instead of changing trusted pins."""
    specs = _roots(requests)
    pinned = linux.wheels(list(linux.PACKAGES))
    if any(pinned[name]["version"] not in specs[name] for name in pinned.keys() & specs.keys()):
        raise ValueError("Requested version conflicts with bundled wheel")
    deadline = monotonic() + 90
    pending = deque(sorted(specs))
    lock = {}
    count = total = 0
    while pending:
        name = pending.popleft()
        if name in lock:
            continue
        if name in pinned:
            entry = pinned[name]
        else:
            count += 1
            if count > _MAX_NEW:
                raise ValueError("Too many new wheels")
            try:
                entry = _wheel(name, specs[name], deadline)
                _metadata(name, entry, deadline)
            except (TypeError, AttributeError, RecursionError, UndefinedComparison, UndefinedEnvironmentName):
                raise ValueError("Invalid PyPI metadata") from None
            total += entry["bytes"]
            if total > _MAX_BYTES:
                raise ValueError("New wheels exceed download limit")
        lock[name] = entry
        for dep in entry["requires"]:
            spec = SpecifierSet(entry.get("constraints", {}).get(dep, ""))
            specs[dep] = specs.get(dep, SpecifierSet()) & spec
            pending.append(dep)
    validate(requests, lock)
    return dict(sorted(lock.items()))


def validate(requests, lock):
    """Check an approval-bound lock offline, including reachability and every recorded constraint."""
    roots = _roots(requests)
    pinned = linux.wheels(list(linux.PACKAGES))
    if not isinstance(lock, dict) or len(lock) > len(pinned) + _MAX_NEW:
        raise ValueError("Invalid wheel lock")
    pending = deque(roots.items())
    seen = set()
    total = count = 0
    while pending:
        name, spec = pending.popleft()
        entry = lock.get(name)
        if not isinstance(entry, dict) or not isinstance(entry.get("version"), str) or entry["version"] not in spec:
            raise ValueError(f"Missing or incompatible wheel for {name}")
        if name in seen:
            continue
        seen.add(name)
        if name in pinned:
            if entry != pinned[name]:
                raise ValueError("Bundled wheel changed")
            pending.extend((dep, SpecifierSet()) for dep in entry["requires"])
            continue
        if set(entry) != _FIELDS:
            raise ValueError("Invalid dynamic wheel fields")
        version, _ = _identity(name, entry)
        count += 1
        total += entry["bytes"]
        edges = entry["constraints"]
        if (count > _MAX_NEW or total > _MAX_BYTES or entry["version"] != str(version)
                or entry["source"] != f"https://pypi.org/project/{name}/{version}/"
                or entry["license"] != _license(entry["license"])
                or not isinstance(edges, dict) or len(edges) > len(pinned) + _MAX_NEW
                or any(_name(k) != k or not isinstance(v, str) or len(v) > 512 for k, v in edges.items())
                or entry["requires"] != sorted(edges)):
            raise ValueError("Invalid dynamic wheel lock")
        pending.extend((dep, SpecifierSet(v)) for dep, v in edges.items())
    if seen != set(lock):
        raise ValueError("Unrequested wheel in lock")
