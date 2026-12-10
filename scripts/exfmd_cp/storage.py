"""Append-only, channel-separated capture. No simulator or detector imports."""
import hashlib
import json
import re
import threading
import time
from pathlib import Path

CHANNELS = ("perception", "cpm", "f2md", "reference")
FOLDERS = ("raw", "tabular", "graphs", "reference", "annotations", "metadata", "reports")
FINALIZED = "finalized"


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def json_lines(path):
    path = Path(path)
    if path.exists():
        with path.open(encoding="utf-8-sig") as stream:
            for line_number, line in enumerate(stream, 1):
                if line.strip():
                    try:
                        yield json.loads(line)
                    except json.JSONDecodeError as error:
                        raise ValueError(f"Invalid JSON at {path}:{line_number}: {error}") from error


def channel_events(run_dir, channel):
    yield from json_lines(run_dir / f"{channel}.jsonl")
    yield from json_lines(run_dir / FINALIZED / f"{channel}.jsonl")


def digest(path):
    hasher = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def safe_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", value):
        raise ValueError("run_id must be 1..120 letters, digits, dots, underscores or hyphens")
    return value


class Recorder:
    """Create one new run; serialize every callback, including identical messages.

    Payload is untouched inside an envelope. Flush each record. Filesystem errors
    propagate; callers must log failures rather than claim a complete capture.
    No resume: use a new run ID after interruption. Unfinished JSON is an error.
    """

    def __init__(self, root, run_id, metadata=None, *, segment=None):
        self.root = Path(root)
        self.run_id = safe_id(run_id)
        self.record_prefix = f"{self.run_id}:{safe_id(segment)}" if segment else self.run_id
        self.lock = threading.RLock()
        self.counts = dict.fromkeys(CHANNELS, 0)
        for folder in FOLDERS:
            (self.root / folder).mkdir(parents=True, exist_ok=True)
        self.path = self.root / "raw" / self.run_id
        self.path.mkdir(exist_ok=False)
        self.metadata = dict(metadata or {})
        self.metadata.update(run_id=self.run_id, schema_version=1, capture_complete=False)
        write_json(self.root / "metadata" / f"{self.run_id}.json", self.metadata)
        self.streams = {channel: (self.path / f"{channel}.jsonl").open("x", encoding="utf-8", newline="\n")
                        for channel in CHANNELS}

    def append(self, channel, payload, *, observer_id=None, source=None,
               acquisition_monotonic_s=None):
        if channel not in CHANNELS:
            raise ValueError(f"Unknown capture channel {channel}")
        with self.lock:
            number = self.counts[channel]
            event = {"record_id": f"{self.record_prefix}:{channel}:{number:09d}",
                     "run_id": self.run_id, "channel": channel, "observer_id": observer_id,
                     "acquisition_monotonic_s": acquisition_monotonic_s,
                     "capture_unix_ns": time.time_ns(), "source": source, "payload": payload}
            line = json.dumps(event, ensure_ascii=False, allow_nan=False)
            self.streams[channel].write(line + "\n")
            self.streams[channel].flush()
            self.counts[channel] += 1
            return event["record_id"]

    def close(self, complete=True):
        with self.lock:
            for stream in self.streams.values():
                stream.close()
            self.metadata.update(capture_complete=complete, capture_counts=self.counts)
            write_json(self.root / "metadata" / f"{self.run_id}.json", self.metadata)
            files = {p.relative_to(self.path).as_posix(): digest(p)
                     for p in sorted(self.path.rglob("*")) if p.is_file()}
            write_json(self.root / "metadata" / f"{self.run_id}.manifest.json", files)

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        self.close(complete=kind is None)
