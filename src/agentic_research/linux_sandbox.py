"""Standalone rootless Ubuntu runner for the optional WSL experiment environment."""

import json
import os
from pathlib import Path
import subprocess
from time import monotonic


# The unprivileged user manager may not have the CPU controller delegated.
# Enforce CPU affinity as well and prevent the program from changing it.
_SCOPE = r"""
import os, sys
from pathlib import Path
path = Path('/sys/fs/cgroup' + Path('/proc/self/cgroup').read_text().strip().split(':')[-1])
for key, cap in zip(('memory.max', 'memory.swap.max', 'pids.max'), sys.argv[1:4]):
    if int((path / key).read_text()) > int(cap):
        raise RuntimeError('Missing cgroup limits')
os.sched_setaffinity(0, sorted(os.sched_getaffinity(0))[:int(sys.argv[4])])
os.execv(sys.argv[5], sys.argv[5:])
"""

# The filter is installed inside the fresh network, PID, mount and user
# namespaces before adding any provisioned package to the interpreter path.
_CHILD = r"""
import ctypes as c, errno, json, os, runpy, sys
from pathlib import Path

status = dict(row.split(':', 1) for row in Path('/proc/self/status').read_text().splitlines() if ':' in row)
if (os.getuid() != 65534 or int(status['CapEff'], 16) or int(status['NoNewPrivs']) != 1
        or not os.statvfs('/').f_flag & os.ST_RDONLY):
    raise RuntimeError('Isolation policy not active')

class Arg(c.Structure):
    _fields_ = [('arg', c.c_uint), ('op', c.c_uint), ('mask', c.c_uint64), ('value', c.c_uint64)]

lib = c.CDLL('libseccomp.so.2')
lib.seccomp_init.restype = c.c_void_p
lib.seccomp_rule_add_array.argtypes = [c.c_void_p, c.c_uint, c.c_int, c.c_uint, c.POINTER(Arg)]
lib.seccomp_load.argtypes = [c.c_void_p]
ctx = lib.seccomp_init(0x7fff0000)
if not ctx:
    raise RuntimeError('No filter')

def deny(name, arg=None, error=errno.EPERM):
    nr = lib.seccomp_syscall_resolve_name(name.encode())
    if nr < 0 or lib.seccomp_rule_add_array(ctx, 0x50000 | error, nr, int(arg is not None),
                                            None if arg is None else c.byref(arg)):
        raise RuntimeError('Cannot restrict ' + name)

for name in (
    'unshare setns mount umount2 pivot_root chroot fsopen fsconfig fsmount fspick open_tree move_mount '
    'mount_setattr bpf ptrace process_vm_readv process_vm_writev pidfd_getfd userfaultfd '
    'open_by_handle_at name_to_handle_at add_key keyctl request_key perf_event_open '
    'init_module finit_module delete_module kexec_load reboot swapon swapoff '
    'sched_setaffinity io_uring_setup io_uring_register io_uring_enter '
    'kill tkill pidfd_send_signal fork vfork execve execveat'
).split():
    deny(name)
deny('clone3', error=errno.ENOSYS)
# Only thread creation. Forbid CLONE_NEWUSER even if combined with thread flags.
deny('clone', Arg(0, 7, 0x10000, 0))
deny('clone', Arg(0, 7, 0x10000000, 0x10000000))
deny('socket', Arg(0, 1, 1, 0))  # SCMP_CMP_NE, AF_UNIX
if lib.seccomp_load(ctx):
    raise RuntimeError('Cannot activate filter')
sys.path.append('/packages')
cuda = os.environ.get('CUDA_VISIBLE_DEVICES') == '0'
write, dumps = os.write, json.dumps
marker = os.urandom(16).hex()
print('sandbox-ready ' + marker, flush=True)
try:
    runpy.run_path('/tmp/experiment.py', run_name='__main__')
except SystemExit as exc:
    if exc.code not in (None, 0):
        raise
torch = sys.modules.get('torch')
if cuda and getattr(torch, '__file__', None) == '/packages/torch/__init__.py':
    proof = dict(gpu=torch.cuda.get_device_name(0), peak_bytes=torch.cuda.max_memory_allocated(0))
    write(2, ('\n' + marker + 'sandbox-cuda ' + dumps(proof) + '\n').encode())
"""

# Only this trusted process talks to the caller. Its child has independent
# pipes and receives the registered input, never a host descriptor or path.
_SUPERVISOR = r"""
import ctypes, json, os, resource, select, subprocess, sys, tempfile, time
if ctypes.CDLL(None).prctl(4, 0, 0, 0, 0) != 0:
    raise RuntimeError('Supervisor isolation failed')
data = json.load(sys.stdin)
limits = data['limits']
size = limits['tmpfs_mb'] * 1024**2
for option, cap in ((resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, size), (resource.RLIMIT_NOFILE, 512)):
    resource.setrlimit(option, (cap, cap))
with open('/tmp/experiment.py', 'x', encoding='utf-8') as f:
    f.write(data['source'])
with tempfile.TemporaryFile() as f:
    f.write(data['inputs'].encode('utf-8'))
    f.seek(0)
    child = subprocess.Popen([sys.executable, '-I', '-S', '-B', '-u', '-c', sys.argv[1]],
                             stdin=f, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
marker = b'sandbox-ready '
header_size = len(marker) + 32 + 1
buffers = {'stdout': bytearray(), 'stderr': bytearray()}
pipes = {child.stdout: 'stdout', child.stderr: 'stderr'}
deadline = time.monotonic() + limits['timeout_seconds']
error = None
while not error and (pipes or child.poll() is None):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        error = 'timeout'
        break
    usage = os.statvfs('/tmp')
    if (usage.f_blocks - usage.f_bfree) * usage.f_frsize > size:
        error = 'temporary_limit'
        break
    for pipe in select.select(list(pipes), [], [], min(remaining, 0.05))[0]:
        key = pipes[pipe]
        chunk = os.read(pipe.fileno(), 8192)
        if not chunk:
            del pipes[pipe]
            continue
        limit = limits[key+'_bytes'] + (header_size if key == 'stdout' else 0)
        left = limit - len(buffers[key])
        buffers[key].extend(chunk[:left])
        if len(chunk) > left:
            error = 'output_limit'
            break
usage = os.statvfs('/tmp')
if (usage.f_blocks - usage.f_bfree) * usage.f_frsize > size:
    error = 'temporary_limit'
if error:
    child.kill()
code = child.wait(timeout=2)
header = buffers['stdout'][:header_size]
if not header.startswith(marker) or not header.endswith(b'\n') or len(header) != header_size:
    raise RuntimeError('Sandbox startup failed')
del buffers['stdout'][:header_size]
if not (code or error) and os.environ.get('CUDA_VISIBLE_DEVICES') == '0':
    # An ordinary program log or early exit must not be mistaken for telemetry.
    # Allocation counters are supporting evidence, not proof of model semantics.
    prefix = b'\n' + header[len(marker):-1] + b'sandbox-cuda '
    diagnostic, found, proof = buffers['stderr'].rpartition(prefix)
    if not found:
        error = 'cuda_unused'
    else:
        buffers['stderr'] = diagnostic + b'\nsandbox-cuda ' + proof
out = {k: v.decode('utf-8', 'replace').encode()[:limits[k+'_bytes']].decode('utf-8','ignore')
       for k,v in buffers.items()}
print(json.dumps(dict(out, error=error or ('exit' if code else None), exit_code=code)))
"""


def _command(bwrap, packages, model, device, limits):
    memory, pids, cpus = limits["memory_mb"], limits["pids"], limits["cpus"]
    cmd = ["/usr/bin/systemd-run", "--user", "--scope", "--quiet", "--collect",
           "-p", f"MemoryMax={memory}M", "-p", "MemorySwapMax=0", "-p", f"CPUQuota={cpus*100}%",
           "-p", f"TasksMax={pids}", "/usr/bin/python3", "-I", "-S", "-c", _SCOPE,
           str(memory * 1024**2), "0", str(pids), str(cpus), str(bwrap),
           "--unshare-all", "--unshare-user", "--uid", "65534", "--gid", "65534",
           "--cap-drop", "ALL", "--new-session", "--die-with-parent", "--clearenv",
           "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp", "--chdir", "/tmp"]
    for name in ("/usr/bin/python3.10", "/usr/lib/python3.10", "/usr/lib/x86_64-linux-gnu"):
        cmd.extend(["--ro-bind", name, name])
    cmd.extend(["--symlink", "usr/lib", "/lib", "--symlink", "/usr/lib/x86_64-linux-gnu/ld-linux-x86-64.so.2",
                "/lib64/ld-linux-x86-64.so.2", "--ro-bind", str(packages), "/packages"])
    if model:
        cmd.extend(["--ro-bind", str(model), "/model"])
    env = dict(HOME="/tmp", USER="research", LANG="C.UTF-8", PATH="/usr/bin", HF_HUB_OFFLINE="1",
               TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS=str(cpus),
               OPENBLAS_NUM_THREADS=str(cpus), MKL_NUM_THREADS=str(cpus))
    if device == "cuda":
        cmd.extend(["--dev-bind", "/dev/dxg", "/dev/dxg"])
        for name in ("/usr/lib/wsl/lib", "/usr/lib/wsl/drivers"):
            cmd.extend(["--ro-bind", name, name])
        env.update(LD_LIBRARY_PATH="/usr/lib/wsl/lib", CUDA_VISIBLE_DEVICES="0")
    for key, value in env.items():
        cmd.extend(["--setenv", key, value])
    return cmd + ["--remount-ro", "/dev", "--remount-ro", "/", "--",
                  "/usr/bin/python3.10", "-I", "-S", "-B", "-u", "-c", _SUPERVISOR, _CHILD]


def _result(output, device, limits):
    record = json.loads(output)
    if not isinstance(record, dict) or set(record) != {"exit_code", "error", "stdout", "stderr"}:
        raise ValueError("Unconfirmed Linux supervisor response")
    code, error = record["exit_code"], record["error"]
    if (type(code) is not int or error not in (None, "exit", "timeout", "output_limit", "temporary_limit",
                                               "cuda_unused") or (error is None and code) or (error == "exit" and not code)):
        raise ValueError("Unconfirmed program status")
    for name in ("stdout", "stderr"):
        if not isinstance(record[name], str) or len(record[name].encode()) > limits[name + "_bytes"]:
            raise ValueError("Invalid program stream")
    if device == "cuda" and error is None:
        _, found, line = record["stderr"].rstrip("\n").rpartition("\nsandbox-cuda ")
        proof = json.loads(line) if found else {}
        if (isinstance(proof, dict) and isinstance(proof.get("gpu"), str) and proof["gpu"].strip()
                and type(proof.get("peak_bytes")) is int and proof["peak_bytes"] > 0):
            record.update(gpu=proof["gpu"], peak_bytes=proof["peak_bytes"])
        else:
            record["error"] = "cuda_unused"
    return dict(record, ok=record["error"] is None)


def run(bwrap: Path, packages: Path, model: Path | None, device: str, source: str, inputs: dict, limits: dict):
    """Run one program in an isolated scope. Fail closed on unconfirmed dispatch."""
    if device not in ("cpu", "cuda") or not isinstance(inputs, dict) or not isinstance(source, str):
        raise ValueError("Invalid program request")
    for path in (bwrap, packages, model):
        if path is not None and (not path.is_absolute() or path.is_symlink() or path.resolve() != path):
            raise ValueError("Expected absolute trusted provisioning paths")
    if not bwrap.is_file() or not packages.is_dir() or (model is not None and not model.is_dir()):
        raise ValueError("Provisioned files unavailable")
    required = ("cpus", "pids", "memory_mb", "tmpfs_mb", "timeout_seconds", "stdout_bytes",
                "stderr_bytes", "source_bytes", "input_bytes")
    if any(type(limits.get(k)) is not int or limits[k] < 1 for k in required):
        raise ValueError("Missing resource limits")
    data = json.dumps(inputs, ensure_ascii=False, allow_nan=False) + "\n"
    if not source.strip() or len(source.encode()) > limits["source_bytes"] or len(data.encode()) > limits["input_bytes"]:
        raise ValueError("Invalid program or inputs")
    command = _command(bwrap, packages, model, device, limits)
    packet = json.dumps(dict(inputs=data, source=source, limits=limits), allow_nan=False)
    env = dict(PATH="/usr/bin:/bin", LANG="C.UTF-8", XDG_RUNTIME_DIR=f"/run/user/{os.getuid()}")
    started = monotonic()
    try:
        result = subprocess.run(command, cwd="/", input=packet.encode(), capture_output=True,
                                timeout=limits["timeout_seconds"] + 10, env=env)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("Unconfirmed sandbox execution") from exc
    if result.returncode:
        raise ValueError("Sandbox could not confirm isolation or completion")
    return dict(_result(result.stdout, device, limits), elapsed_ms=round(1000 * (monotonic() - started)))
