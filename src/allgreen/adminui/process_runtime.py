"""Current process info and controls.

Stop/Restart use systemd (systemctl). Exit and Kill terminate this interpreter.
"""

from __future__ import annotations

import getpass
import os
import platform
import re
import shlex
import socket
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

_SERVICE_RE = re.compile(r"([A-Za-z0-9@._:\\-]+\.service)")
_HEX_ID_RE = re.compile(r"[0-9a-f]{12,64}")


@dataclass
class RuntimeInfo:
    """Snapshot of how the current process is running."""

    pid: int
    ppid: int
    parent: str
    user: str
    hostname: str
    system: str
    python: str
    command: str
    cwd: str
    started_at: datetime | None
    uptime_sec: float | None
    rss_bytes: int | None
    cpu: str
    loadavg: str
    systemd: str
    systemd_service: str | None
    systemd_user: bool
    container: str


def collect_runtime() -> RuntimeInfo:
    """Collect pid, uptime, user, host, systemd, and container info."""
    pid = os.getpid()
    ppid = os.getppid()
    uid = _uid()
    euid = _euid()
    user = getpass.getuser()
    if uid is not None:
        user = f"{user} (uid {uid})"
        if euid is not None and euid != uid:
            user = f"{user}, euid {euid}"

    started, rss, cpu = _timing_and_rss(pid)
    uptime = None
    if started is not None:
        uptime = max(0.0, (datetime.now() - started).total_seconds())

    service, user_unit, scope_unit, state, fragment = _systemd(pid)
    systemd = _systemd_label(service, user_unit, scope_unit, state, fragment)
    kind, cid = _container()

    return RuntimeInfo(
        pid=pid,
        ppid=ppid,
        parent=_parent_label(ppid),
        user=user,
        hostname=_hostname(),
        system=platform.platform(),
        python=f"{platform.python_version()} ({sys.executable})",
        command=" ".join(shlex.quote(a) for a in sys.argv),
        cwd=os.getcwd(),
        started_at=started,
        uptime_sec=uptime,
        rss_bytes=rss,
        cpu=cpu or "—",
        loadavg=_loadavg(),
        systemd=systemd,
        systemd_service=service,
        systemd_user=user_unit,
        container=_container_label(kind, cid),
    )


def systemctl_action(action: str, info: RuntimeInfo) -> tuple[bool, str]:
    """Stop or restart the current process systemd unit.

    action is "stop" or "restart". Returns (success, status text).
    """
    if action not in ("stop", "restart"):
        return False, f"Unknown action: {action}"
    unit = info.systemd_service
    if not unit:
        return False, "Process is not a systemd service — nothing for systemctl to act on"
    cmd = ["systemctl", "--no-ask-password"]
    if info.systemd_user:
        cmd.append("--user")
    cmd += [action, unit]
    shown = " ".join(shlex.quote(p) for p in cmd)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except FileNotFoundError:
        return False, "systemctl not found in PATH"
    except subprocess.TimeoutExpired:
        return False, f"{shown}: no response within 20 s"
    except OSError as ex:
        return False, f"{shown}: {ex}"
    text = "\n".join(p.strip() for p in (proc.stdout, proc.stderr) if p and p.strip())
    if proc.returncode == 0:
        return True, text or f"{shown}: done"
    return False, text or f"{shown}: exit code {proc.returncode}"


def exit_process() -> None:
    """Graceful interpreter shutdown."""
    sys.exit(0)


def kill_process() -> None:
    """Immediate exit without cleanup or atexit."""
    os._exit(1)


def format_started(info: RuntimeInfo) -> str:
    if info.started_at is None:
        return "—"
    return info.started_at.strftime("%Y-%m-%d %H:%M:%S")


def format_uptime(info: RuntimeInfo) -> str:
    if info.uptime_sec is None:
        return "—"
    total = int(info.uptime_sec)
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days} d")
    if days or hours:
        parts.append(f"{hours} h")
    if days or hours or minutes:
        parts.append(f"{minutes} min")
    parts.append(f"{seconds} s")
    return " ".join(parts)


def format_rss(info: RuntimeInfo) -> str:
    n = info.rss_bytes
    if n is None:
        return "—"
    size = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(size)} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{n} B"


def _uid() -> int | None:
    getuid = getattr(os, "getuid", None)
    if getuid is None:
        return None
    try:
        return int(getuid())
    except OSError:
        return None


def _euid() -> int | None:
    geteuid = getattr(os, "geteuid", None)
    if geteuid is None:
        return None
    try:
        return int(geteuid())
    except OSError:
        return None


def _hostname() -> str:
    host = socket.gethostname()
    try:
        fqdn = socket.getfqdn()
    except OSError:
        fqdn = host
    if fqdn and fqdn != host:
        return f"{host} ({fqdn})"
    return host or "—"


def _loadavg() -> str:
    try:
        one, five, fifteen = os.getloadavg()
    except OSError:
        return "—"
    return f"{one:.2f}  {five:.2f}  {fifteen:.2f}"


def _timing_and_rss(pid: int) -> tuple[datetime | None, int | None, str | None]:
    started = _linux_started()
    rss = _linux_rss()
    ps_started, ps_rss, cpu = _ps_snapshot(pid)
    return started or ps_started, rss if rss is not None else ps_rss, cpu


def _linux_started() -> datetime | None:
    stat_path = Path("/proc/self/stat")
    if not stat_path.is_file():
        return None
    try:
        raw = stat_path.read_text(errors="replace")
        fields = raw[raw.rfind(")") + 2 :].split()
        start_ticks = int(fields[19])
        clk = os.sysconf("SC_CLK_TCK")
        btime = None
        for line in Path("/proc/stat").read_text(errors="replace").splitlines():
            if line.startswith("btime "):
                btime = int(line.split()[1])
                break
        if btime is None or clk <= 0:
            return None
        return datetime.fromtimestamp(btime + start_ticks / clk)
    except (OSError, ValueError, IndexError):
        return None


def _linux_rss() -> int | None:
    status = Path("/proc/self/status")
    if not status.is_file():
        return None
    try:
        for line in status.read_text(errors="replace").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        return None
    return None


def _ps_snapshot(pid: int) -> tuple[datetime | None, int | None, str | None]:
    """lstart, rss (bytes) and %cpu via ps. LC_ALL=C fixes the date format."""
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "lstart=,rss=,%cpu="],
            capture_output=True,
            text=True,
            timeout=2,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None, None, None
    parts = (proc.stdout or "").split()
    if len(parts) < 7:
        return None, None, None
    cpu = parts[-1]
    rss = None
    try:
        rss = int(parts[-2]) * 1024
    except ValueError:
        rss = None
    started = None
    try:
        started = datetime.strptime(" ".join(parts[:-2]), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        started = None
    return started, rss, cpu


def _parent_label(ppid: int) -> str:
    comm = _ps_comm(ppid)
    if comm:
        return f"{ppid} ({comm})"
    return str(ppid)


def _ps_comm(pid: int) -> str | None:
    try:
        proc = subprocess.run(
            ["ps", "-p", str(pid), "-o", "comm="],
            capture_output=True,
            text=True,
            timeout=2,
            env={**os.environ, "LC_ALL": "C"},
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    text = (proc.stdout or "").strip()
    return text or None


def _cgroup_paths() -> list[str]:
    path = Path("/proc/self/cgroup")
    if not path.is_file():
        return []
    found: list[str] = []
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[2] and parts[2] not in found:
            found.append(parts[2])
    return found


def _systemd(pid: int) -> tuple[str | None, bool, str | None, str | None, str | None]:
    """Returns service, user-mode, other unit, ActiveState, FragmentPath."""
    service, user_mode, other = _systemd_from_cgroup()
    if service is None:
        found = _systemd_from_systemctl(pid)
        if found is not None:
            service, user_mode = found
    state, fragment = (None, None)
    if service:
        shown = _systemctl_show(service, user_mode)
        state = _join_state(shown.get("ActiveState"), shown.get("SubState"))
        fragment = (shown.get("FragmentPath") or "").strip() or None
    return service, user_mode, other, state, fragment


def _systemd_from_cgroup() -> tuple[str | None, bool, str | None]:
    service = None
    user_mode = False
    other = None
    for path in _cgroup_paths():
        parts = [p for p in path.split("/") if p]
        user_mode = user_mode or any(
            p == "user.slice" or (p.startswith("user-") and p.endswith(".slice")) or p.startswith("user@")
            for p in parts
        )
        units = [p for p in parts if p.endswith(".service") or p.endswith(".scope")]
        app = [
            u
            for u in units
            if not u.startswith("user@")
            and u not in ("init.scope",)
            and not u.startswith("docker-")
            and not u.startswith("containerd-")
            and not u.startswith("libpod-")
            and not u.startswith("crio-")
        ]
        for unit in app:
            if unit.endswith(".service"):
                service = unit
            elif other is None:
                other = unit
    return service, user_mode, other


def _systemd_from_systemctl(pid: int) -> tuple[str, bool] | None:
    for user_mode in (False, True):
        cmd = ["systemctl"]
        if user_mode:
            cmd.append("--user")
        cmd += ["status", str(pid), "--no-pager", "-n", "0"]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=2)
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return None
        if proc.returncode != 0:
            continue
        match = _SERVICE_RE.search((proc.stdout or "") + "\n" + (proc.stderr or ""))
        if match and not match.group(1).startswith("user@"):
            return match.group(1), user_mode
    return None


def _systemctl_show(unit: str, user_mode: bool) -> dict[str, str]:
    cmd = ["systemctl", "--no-ask-password"]
    if user_mode:
        cmd.append("--user")
    cmd += [
        "show",
        unit,
        "-p",
        "ActiveState",
        "-p",
        "SubState",
        "-p",
        "FragmentPath",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return {}
    data: dict[str, str] = {}
    for line in (proc.stdout or "").splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            data[key] = value
    return data


def _join_state(active: str | None, sub: str | None) -> str | None:
    active = (active or "").strip()
    sub = (sub or "").strip()
    if active and sub and sub != active:
        return f"{active}/{sub}"
    return active or sub or None


def _systemd_label(
    service: str | None,
    user_mode: bool,
    other: str | None,
    state: str | None,
    fragment: str | None,
) -> str:
    if service:
        bits = [service, "user" if user_mode else "system"]
        if state:
            bits.append(state)
        if fragment:
            bits.append(fragment)
        return ", ".join(bits)
    if other:
        return f"{other} (unit, not a service)"
    if os.environ.get("INVOCATION_ID"):
        return f"systemd (INVOCATION_ID {os.environ['INVOCATION_ID']}), unit unknown"
    return "not under systemd"


def _container() -> tuple[str | None, str | None]:
    paths = _cgroup_paths()
    blob = "\n".join(paths).lower()
    dockerenv = Path("/.dockerenv").is_file()
    podmanenv = Path("/run/.containerenv").is_file()
    kind = None
    if dockerenv or "docker" in blob:
        kind = "docker"
    elif podmanenv or "libpod" in blob or "podman" in blob:
        kind = "podman"
    elif "kubepods" in blob or os.environ.get("KUBERNETES_SERVICE_HOST"):
        kind = "kubernetes"
    elif "containerd" in blob or "crio" in blob:
        kind = "containerd"
    if kind is None:
        return None, None
    match = _HEX_ID_RE.search("\n".join(paths))
    cid = match.group(0) if match else None
    if cid is None:
        host = socket.gethostname()
        if re.fullmatch(r"[0-9a-f]{12,64}", host):
            cid = host
    return kind, cid


def _container_label(kind: str | None, cid: str | None) -> str:
    if not kind:
        return "not in a container"
    if cid:
        return f"{kind} {cid[:12]}"
    return kind
