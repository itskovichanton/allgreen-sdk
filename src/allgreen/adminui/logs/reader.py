"""Stream JSON lines from .txt and .zip without loading the whole file."""

import json
import re
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterator, Optional, TextIO

from src.allgreen.adminui.logs.catalog import LogCatalog, LogFileRef
from src.mybootstrap_ioc_itskovichanton.ioc import bean

_BLOCK = 64 * 1024

# top-level string fields common in corrupted logs
_STR_FIELD_RE = re.compile(r'"(t|action|desc|method|url)"\s*:\s*"((?:\\.|[^"\\])*)"')
_ELAPSED_RE = re.compile(r'"elapsed"\s*:\s*([0-9]+(?:\.[0-9]+)?)')
_PROC_RE = re.compile(r'"proc_name"\s*:\s*"((?:\\.|[^"\\])*)"')
_QUERY_RE = re.compile(r'"query"\s*:\s*"((?:\\.|[^"\\])*)"')
_PARAMS_RE = re.compile(r'"parameters"\s*:\s*(\[(?:[^\[\]]|\[[^\]]*\])*\])')


def _parse_ts(value) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    s = str(value).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _in_range(ts: Optional[datetime], t_from: Optional[datetime], t_to: Optional[datetime]) -> bool:
    if ts is None:
        return t_from is None and t_to is None
    if t_from and ts < t_from:
        return False
    if t_to and ts > t_to:
        return False
    return True


def _archive_may_overlap(archive_date: Optional[date], t_from: Optional[datetime], t_to: Optional[datetime]) -> bool:
    """Skip a zip when its rotation day is clearly out of range."""
    if archive_date is None:
        return True
    if t_from and archive_date < t_from.date():
        return False
    if t_to and archive_date > t_to.date():
        return False
    return True


def iter_lines_reversed(path: Path) -> Iterator[str]:
    """Read a text file from the end in chunks — recent entries without the whole file in RAM."""
    with path.open("rb") as f:
        f.seek(0, 2)
        pos = f.tell()
        tail = b""
        while pos > 0:
            read_size = min(_BLOCK, pos)
            pos -= read_size
            f.seek(pos)
            chunk = f.read(read_size)
            data = chunk + tail
            lines = data.split(b"\n")
            tail = lines[0]
            for line in reversed(lines[1:]):
                if line.strip():
                    yield line.decode("utf-8", errors="replace")
        if tail.strip():
            yield tail.decode("utf-8", errors="replace")


def iter_lines_forward(stream: TextIO) -> Iterator[str]:
    for line in stream:
        line = line.strip()
        if line:
            yield line


def iter_logical_lines_reversed(path: Path) -> Iterator[str]:
    """
    JSON entries from the end. Trailing fragments without a leading `{` (newlines in result/error)
    are merged with the previous entry in the file.
    """
    pending_tails: list[str] = []
    for line in iter_lines_reversed(path):
        s = line.strip()
        if not s:
            continue
        if not s.startswith("{"):
            pending_tails.append(s)
            continue
        if pending_tails:
            s = s + "\n" + "\n".join(reversed(pending_tails))
            pending_tails.clear()
        yield s


def iter_logical_lines_forward(stream: TextIO) -> Iterator[str]:
    buf: Optional[str] = None
    for line in iter_lines_forward(stream):
        s = line.strip()
        if not s:
            continue
        if s.startswith("{"):
            if buf is not None:
                yield buf
            buf = s
        elif buf is not None:
            buf = buf + "\n" + s
    if buf is not None:
        yield buf


def loads_log_line(line: str) -> Optional[dict]:
    """
    Strict JSON, otherwise soft recovery for corrupted logs
    (nested JSON/traceback without escaped quotes).
    """
    s = (line or "").strip()
    if not s:
        return None
    try:
        obj = json.loads(s)
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        pass
    return _loads_broken(s)


def _loads_broken(line: str) -> Optional[dict]:
    entry: dict = {}
    m = re.search(r'"t"\s*:\s*"([^"]+)"', line)
    if not m:
        return None
    entry["t"] = m.group(1)

    m = _ELAPSED_RE.search(line)
    if m:
        raw = m.group(1)
        entry["elapsed"] = float(raw) if "." in raw else int(raw)

    for key, val in _STR_FIELD_RE.findall(line):
        if key != "t":
            entry[key] = val

    kwargs: dict = {}
    m = _PROC_RE.search(line)
    if m:
        kwargs["proc_name"] = m.group(1)
    m = _QUERY_RE.search(line)
    if m:
        kwargs["query"] = m.group(1)
    m = _PARAMS_RE.search(line)
    if m:
        try:
            kwargs["parameters"] = json.loads(m.group(1))
        except json.JSONDecodeError:
            kwargs["parameters"] = m.group(1)
    if kwargs:
        entry["kwargs"] = kwargs

    idx = line.find('"result":')
    if idx >= 0:
        start = idx + len('"result":')
        end = len(line)
        for marker in (', "elapsed"', ',"elapsed"', ', "error"', ',"error"'):
            j = line.find(marker, start)
            if j >= 0:
                end = min(end, j)
        raw = line[start:end].strip().rstrip(",").strip()
        # if truncated before object close — drop trailing }
        if raw.endswith("}") and raw.count("{") < raw.count("}"):
            raw = raw[:-1].rstrip().rstrip(",")
        try:
            entry["result"] = json.loads(raw)
        except json.JSONDecodeError:
            entry["result"] = raw

    idx = line.find('"error": "')
    if idx >= 0:
        start = idx + len('"error": "')
        raw = line[start:]
        if raw.endswith('"}'):
            raw = raw[:-2]
        elif raw.endswith('"'):
            raw = raw[:-1]
        entry["error"] = raw

    return entry


@bean
class LogReader:
    """Iterate log JSON entries without holding the whole file in memory."""

    catalog: LogCatalog

    def iter_entries(
        self,
        kind: str,
        *,
        t_from: Optional[datetime] = None,
        t_to: Optional[datetime] = None,
    ) -> Iterator[dict]:
        for ref in self.catalog.list_files(kind):
            if not _archive_may_overlap(ref.archive_date, t_from, t_to):
                continue
            yield from self._iter_file(ref, t_from=t_from, t_to=t_to)

    def _iter_file(
        self,
        ref: LogFileRef,
        *,
        t_from: Optional[datetime],
        t_to: Optional[datetime],
    ) -> Iterator[dict]:
        if ref.is_zip:
            yield from self._iter_zip(ref.path, t_from=t_from, t_to=t_to)
        else:
            for line in iter_logical_lines_reversed(ref.path):
                entry = loads_log_line(line)
                if entry is None:
                    continue
                ts = _parse_ts(entry.get("t"))
                if t_to and ts and ts > t_to:
                    continue
                if t_from and ts and ts < t_from:
                    break
                if _in_range(ts, t_from, t_to):
                    yield entry

    def _iter_zip(
        self,
        path: Path,
        *,
        t_from: Optional[datetime],
        t_to: Optional[datetime],
    ) -> Iterator[dict]:
        try:
            with zipfile.ZipFile(path, "r") as zf:
                for name in zf.namelist():
                    with zf.open(name) as raw:
                        import io

                        text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace")
                        try:
                            for line in iter_logical_lines_forward(text):
                                entry = loads_log_line(line)
                                if entry is None:
                                    continue
                                ts = _parse_ts(entry.get("t"))
                                if not _in_range(ts, t_from, t_to):
                                    continue
                                yield entry
                        finally:
                            text.detach()
        except (zipfile.BadZipFile, OSError):
            return
