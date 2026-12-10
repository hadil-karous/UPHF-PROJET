"""Optional ROS subscriber and native-log sidecar capture, independent of control."""
import hashlib
import json
import time
from pathlib import Path

from .storage import Recorder


class SidecarWatcher:
    """Poll append logs and immutable trace files, archiving every seen revision.

    Watch directories containing history, NOT overwriting SHM/latest snapshots.
    A revision hash preserves bytes separately from parsed record envelopes.
    Final unterminated JSONL lines wait for a subsequent poll; errors are visible.
    """

    def __init__(self, recorder, directories):
        self.recorder = recorder
        self.directories = [(channel, Path(path)) for channel, path in directories]
        self.seen = {}
        self.line_counts = {}

    def poll(self, final=False):
        for channel, folder in self.directories:
            if not folder.is_dir():
                if final:
                    raise ValueError(f"Missing sidecar directory: {folder}")
                continue
            for path in sorted(folder.rglob("*")):
                if not path.is_file() or path.suffix not in (".json", ".jsonl"):
                    continue
                content = path.read_bytes()
                signature = hashlib.sha256(content).hexdigest()
                key = (channel, str(path.resolve()))
                if self.seen.get(key) == signature:
                    continue
                # Preserve bytes before parsing, including incomplete/malformed
                # revisions. Retrying a partial file does not duplicate its bytes.
                source_key = hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:16]
                archive = self.recorder.path / "native" / channel / source_key / (signature + path.suffix)
                archive.parent.mkdir(parents=True, exist_ok=True)
                if not archive.exists():
                    archive.write_bytes(content)
                partial = False
                try:
                    if path.suffix == ".jsonl":
                        lines = content.decode("utf-8-sig").splitlines(keepends=True)
                        if lines and not lines[-1].endswith(("\n", "\r")):
                            if final:
                                raise ValueError(f"Unterminated final JSONL record: {path}")
                            partial = True
                            lines = lines[:-1]
                        parsed = [json.loads(line) for line in lines if line.strip()]
                        previous = self.line_counts.get(key, [])
                        if parsed[:len(previous)] != previous:
                            raise ValueError(f"Native append log replaced/truncated: {path}")
                        values = parsed[len(previous):]
                    else:
                        values = [json.loads(content)]
                except (json.JSONDecodeError, UnicodeDecodeError):
                    if final:
                        raise ValueError(f"Incomplete native JSON: {path}")
                    continue
                for value in values:
                    self.recorder.append(channel, value, source=archive.relative_to(self.recorder.path).as_posix())
                if path.suffix == ".jsonl":
                    self.line_counts[key] = parsed
                if not partial:
                    self.seen[key] = signature


def record_ros(root, run_id, topics, cpm_topics=(), sidecars=(), metadata=None):
    # Lazy imports keep Windows offline operation independent of ROS installations.
    import rclpy
    from rclpy.executors import ExternalShutdownException
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy
    from std_msgs.msg import String, ByteMultiArray

    if not topics:
        raise ValueError("At least one perception topic is required")
    rclpy.init()
    recorder = Recorder(root, run_id, {"acquisition": "ros2_passive_subscriber",
                                      "topics": topics, "cpm_topics": list(cpm_topics),
                                      "weather": None, "traffic_density": None, **(metadata or {})})
    watcher = SidecarWatcher(recorder, sidecars)

    class PassiveNode(Node):
        def __init__(self):
            super().__init__("exfmd_cp_passive_dataset_recorder")
            self.failure = None
            self.subscriptions_kept = []
            # Best effort accepts reliable and best-effort publishers. Loss is a
            # transport limitation; complete capture requires native trace archives.
            qos = QoSProfile(depth=1000, reliability=ReliabilityPolicy.BEST_EFFORT,
                             durability=DurabilityPolicy.VOLATILE)
            for topic, observer in topics:
                self.subscriptions_kept.append(self.create_subscription(
                    String, topic, lambda msg, t=topic, o=observer: self.perception(t, o, msg), qos))
            for topic in cpm_topics:
                self.subscriptions_kept.append(self.create_subscription(
                    ByteMultiArray, topic, lambda msg, t=topic: self.cpm(t, msg), qos))
            self.create_timer(0.25, self.poll)

        def perception(self, topic, observer, msg):
            # Keep exact original String.data as well as the parsed payload.
            text_path = recorder.path / "ros-perception-strings.jsonl"
            with text_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({"topic": topic, "data": msg.data}) + "\n")
            payload = json.loads(msg.data)
            recorder.append("perception", payload, observer_id=observer, source=topic,
                            acquisition_monotonic_s=time.monotonic())

        def cpm(self, topic, msg):
            content = bytes(v if isinstance(v, int) else v[0] for v in msg.data)
            recorder.append("cpm", {"topic": topic, "bytes": len(content), "hex": content.hex(),
                                    "provenance": "ROS copy; not native radio RX"}, source=topic,
                            acquisition_monotonic_s=time.monotonic())

        def poll(self):
            watcher.poll()

    node = PassiveNode()
    print("Passive ROS subscriptions ready", flush=True)
    complete = False
    try:
        rclpy.spin(node)
        complete = True
    except (KeyboardInterrupt, ExternalShutdownException):
        complete = True
    finally:
        try:
            watcher.poll(final=True)
        except Exception:
            complete = False
            raise
        finally:
            try:
                node.destroy_node()
                rclpy.try_shutdown()
            finally:
                recorder.close(complete=complete)
