"""One immutable Linux image per experiment. Only Docker CLI commands run locally."""

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

from .process import run_process


IMAGE = "python:3.11-slim"
_IMAGE_ENV = {"PATH", "LANG", "GPG_KEY", "PYTHON_VERSION", "PYTHON_SHA256", "PYTHON_PIP_VERSION",
              "PYTHON_SETUPTOOLS_VERSION", "PYTHON_GET_PIP_URL", "PYTHON_GET_PIP_SHA256"}
_LIMITS = dict(timeout_seconds=30, cpus=1, memory_mb=256, pids=32, tmpfs_mb=32,
               source_bytes=65536, input_bytes=524288, stdout_bytes=65536, stderr_bytes=16384)

# Ship a filter even when Docker Desktop has an unconfined daemon default.
# No socket, mount, namespace creation, tracing, BPF, keyring or device setup.
_SYSCALLS = """
access arch_prctl brk chdir chmod clock_getres clock_gettime clock_nanosleep close close_range
copy_file_range dup dup2 dup3 epoll_create epoll_create1 epoll_ctl epoll_pwait epoll_wait
execve exit exit_group faccessat faccessat2 fadvise64 fallocate fchdir fchmod fchmodat fcntl
fdatasync flock fork fstat fstatfs fsync ftruncate futex getcwd getdents getdents64 getegid geteuid
getgid getgroups getitimer getpgid getpgrp getpid getppid getrandom getresgid getresuid getrlimit
getrusage getsid gettid gettimeofday getuid ioctl link linkat lseek lstat madvise membarrier
mincore mkdir mkdirat mmap mprotect mremap munmap nanosleep newfstatat open openat pipe pipe2 poll
ppoll pread64 preadv prlimit64 pselect6 pwrite64 pwritev read readahead readlink readlinkat readv
rename renameat renameat2 restart_syscall rmdir rseq rt_sigaction rt_sigprocmask rt_sigreturn
rt_sigsuspend rt_sigtimedwait sched_getaffinity sched_yield select sendfile set_robust_list
set_tid_address setitimer setpgid setrlimit setsid sigaltstack stat statfs statx symlink symlinkat
sysinfo time times truncate umask uname unlink unlinkat utimensat vfork wait4 waitid write writev
""".split()
_PROFILE = json.dumps({
    "defaultAction": "SCMP_ACT_ERRNO",
    "syscalls": [
        {"names": _SYSCALLS, "action": "SCMP_ACT_ALLOW"},
        # PR_SET_DUMPABLE(0) only. Protect the supervisor's pipe descriptors.
        {"names": ["prctl"], "action": "SCMP_ACT_ALLOW", "args": [
            {"index": 0, "op": "SCMP_CMP_EQ", "value": 4},
            {"index": 1, "op": "SCMP_CMP_EQ", "value": 0},
        ]},
        # Let libc fall back to clone with flags visible to seccomp.
        {"names": ["clone3"], "action": "SCMP_ACT_ERRNO", "errnoRet": 38},
        {"names": ["clone"], "action": "SCMP_ACT_ALLOW",
         "args": [{"index": 0, "op": "SCMP_CMP_MASKED_EQ", "value": 0x7E020080, "valueTwo": 0}]},
    ],
}, separators=(",", ":"))

# This supervisor is the container's PID 1. Ending it also terminates any
# surviving descendants. It accepts no source, paths or limits via the CLI.
_SUPERVISOR = """
import ctypes, json, os, select, subprocess, sys, tempfile, time

with open('/proc/self/status') as f:
    status = dict(line.rstrip().split(':', 1) for line in f if ':' in line)
if (os.getuid() != 65534 or int(status['Seccomp']) != 2 or int(status['NoNewPrivs']) != 1
        or int(status['CapEff'], 16) or not os.statvfs('/').f_flag & os.ST_RDONLY
        or ctypes.CDLL(None).prctl(4, 0, 0, 0, 0) != 0):
    sys.exit('Container policy not active')
packet = json.load(sys.stdin)
with open('experiment.py', 'x', encoding='utf-8') as f:
    f.write(packet['source'])
with tempfile.TemporaryFile() as data:
    data.write(packet['stdin'].encode('utf-8'))
    data.seek(0)
    child = subprocess.Popen([sys.executable, '-I', '-S', '-B', '-u', 'experiment.py'],
                             env={'PATH':'/usr/local/bin:/usr/bin:/bin', 'LANG':'C.UTF-8', 'HOME':'/tmp'},
                             stdin=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
deadline = time.monotonic() + packet['limits']['timeout_seconds']
pipes = {child.stdout: 'stdout', child.stderr: 'stderr'}
buffers = {'stdout': bytearray(), 'stderr': bytearray()}
error = None
while pipes and not error:
    ready = select.select(list(pipes), [], [], max(0, deadline - time.monotonic()))[0]
    if not ready or time.monotonic() > deadline:
        error = 'timeout'
        break
    for pipe in ready:
        name = pipes[pipe]
        chunk = os.read(pipe.fileno(), 8192)
        if not chunk:
            del pipes[pipe]
            continue
        left = packet['limits'][name + '_bytes'] - len(buffers[name])
        buffers[name].extend(chunk[:left])
        if len(chunk) > left:
            error = 'output_limit'
            break
if not error:
    try:
        if child.wait(timeout=max(0, deadline - time.monotonic())):
            error = 'exit'
    except subprocess.TimeoutExpired:
        error = 'timeout'
result = {k: v.decode('utf-8', 'replace').encode()[:packet['limits'][k + '_bytes']].decode('utf-8', 'ignore')
          for k,v in buffers.items()}
print(json.dumps(dict(result, error=error, exit_code=child.returncode)), flush=True)
"""


def _cli(*args, directory, stdin=None, timeout=10):
    # Context discovery needs Docker's user preferences. Actual Docker calls use
    # an empty --config so local proxy credentials cannot enter the container.
    keys = {"PATH", "SYSTEMROOT", "WINDIR", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
            "PROGRAMDATA", "TMP", "TEMP"}
    if args[1] == "context":
        keys.update({"DOCKER_CONFIG", "DOCKER_CONTEXT"})
    env = {k: os.environ[k] for k in keys if k in os.environ}
    try:
        response = run_process(list(args), directory, timeout, stdin, env=env)
    except (OSError, RuntimeError, TimeoutError) as exc:
        raise ValueError("Docker dispatch or cleanup could not be confirmed") from exc
    if response["returncode"] != 0:
        raise ValueError("Docker command failed. Check Linux engine, local image and isolation policy.")
    return response["stdout"].strip()


def _endpoint(executable, directory):
    host = os.environ.get("DOCKER_HOST")
    if not host or os.environ.get("DOCKER_CONTEXT"):
        host = _cli(executable, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}",
                    directory=directory)
    if not re.fullmatch(r"(?:unix:///(?!/)[^?#\0\r\n]+|npipe:////\./pipe/[\w.-]+)", host):
        raise ValueError("A local Docker socket or named pipe is required")
    return host


def _runtime(command, host):
    info = json.loads(command("info", "--format", "{{json .}}"))
    if (not isinstance(info, dict) or info.get("OSType") != "linux" or not info.get("ID")
            or not all(info.get(k) is True for k in ("MemoryLimit", "SwapLimit", "PidsLimit", "CpuCfsQuota"))):
        raise ValueError("Docker requires Linux with memory, swap, PID and CPU limits")
    image = json.loads(command("image", "inspect", "--format", "{{json .}}", IMAGE))
    if (not isinstance(image, dict) or image.get("Os") != "linux"
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(image.get("Id")))
            or not isinstance(image.get("Config"), dict) or image["Config"].get("Volumes")):
        raise ValueError("Expected a local Linux Python image without extra volumes")
    variables = image["Config"].get("Env", [])
    if not isinstance(variables, list) or any(not isinstance(item, str) or "=" not in item
                                              or item.split("=", 1)[0] not in _IMAGE_ENV for item in variables):
        raise ValueError("Unexpected environment in the local Python image")
    policy = _PROFILE + json.dumps(_create_args("<name>", image["Id"]))
    return dict(isolation="docker-linux", image=IMAGE, image_id=image["Id"], limits=_LIMITS.copy(),
                engine=sha256((host + str(info["ID"])).encode()).hexdigest(),
                policy=sha256(policy.encode()).hexdigest())


@contextmanager
def _docker():
    executable = shutil.which("docker")
    if not executable or (os.name == "nt" and not executable.lower().endswith(".exe")):
        raise ValueError("Docker CLI unavailable")
    with TemporaryDirectory() as path:
        directory = Path(path)
        host = _endpoint(executable, directory)
        (directory / "policy.json").write_text(_PROFILE, encoding="ascii")

        def command(*args, **options):
            return _cli(executable, "--config", path, "--host", host, *args, directory=directory, **options)

        yield command, _runtime(command, host)


def inspect_runtime():
    """Resolve image, engine and policy without pulling or executing an image."""
    with _docker() as (_, runtime):
        return runtime


def _create_args(name, image_id):
    limits = _LIMITS
    return [
        "create", "--name", name, "--label", "research.runner=" + name,
        "--pull=never", "--interactive", "--network=none",
        "--read-only", "--ipc=none", "--cap-drop=ALL", "--user=65534:65534",
        "--security-opt=no-new-privileges=true", "--security-opt=seccomp=policy.json",
        "--no-healthcheck", "--log-driver=none", "--ulimit=core=0:0", "--ulimit=nofile=128:128",
        f"--memory={limits['memory_mb']}m", f"--memory-swap={limits['memory_mb']}m",
        f"--cpus={limits['cpus']}", f"--pids-limit={limits['pids']}",
        f"--tmpfs=/tmp:rw,noexec,nosuid,nodev,size={limits['tmpfs_mb']}m,mode=1777",
        "--workdir=/tmp", "--entrypoint=/usr/local/bin/python", image_id, "-I", "-S", "-B", "-u",
        "-c", _SUPERVISOR,
    ]


def _result(output):
    record = json.loads(output)
    if not isinstance(record, dict) or set(record) != {"exit_code", "stdout", "stderr", "error"}:
        raise ValueError("Invalid Docker supervisor response")
    code, error = record["exit_code"], record["error"]
    if (error not in (None, "timeout", "exit", "output_limit")
            or (code is not None and type(code) is not int)
            or (error is None and code != 0)
            or (error == "exit" and not code)):
        raise ValueError("Unconfirmed program exit status")
    for field in ("stdout", "stderr"):
        if not isinstance(record[field], str) or len(record[field].encode()) > _LIMITS[field + "_bytes"]:
            raise ValueError("Invalid captured program stream")
    return dict(record, ok=error is None)


def _create(command, image_id):
    name = "research-" + uuid4().hex
    try:
        container = command(*_create_args(name, image_id))
        if not re.fullmatch("[0-9a-f]{64}", container):
            raise ValueError("Docker did not confirm container identity")
        return container
    except ValueError:
        # A client timeout may still leave an unstarted container. Only clean
        # up an exact ID selected by both this invocation's name and label.
        orphan = command("ps", "--all", "--no-trunc", "--filter", "label=research.runner=" + name,
                         "--filter", f"name=^/{name}$", "--format", "{{.ID}}")
        if orphan:
            if not re.fullmatch("[0-9a-f]{64}", orphan):
                raise ValueError("Docker cleanup target is ambiguous") from None
            command("rm", "--force", orphan)
        raise


def run_program(source, inputs, runtime):
    """Dispatch once. Infrastructure failures raise rather than invite code repair."""
    if (not isinstance(source, str) or not source.strip() or not isinstance(inputs, dict)
            or len(source.encode()) > _LIMITS["source_bytes"]):
        raise ValueError("Invalid Python source or experiment inputs")
    data = json.dumps(inputs, allow_nan=False, ensure_ascii=False) + "\n"
    if len(data.encode()) > _LIMITS["input_bytes"]:
        raise ValueError("Experiment input exceeds limit")
    packet = json.dumps(dict(source=source, stdin=data, limits=_LIMITS), allow_nan=False)
    with _docker() as (command, current):
        if current != runtime:
            raise ValueError("Docker runtime changed since approval")
        container = _create(command, current["image_id"])
        started = monotonic()
        try:
            output = command("start", "--attach", "--interactive", container, stdin=packet,
                             timeout=_LIMITS["timeout_seconds"] + 5)
            result = _result(output)
        finally:
            command("rm", "--force", container)
        return dict(result, elapsed_ms=round((monotonic() - started) * 1000))
