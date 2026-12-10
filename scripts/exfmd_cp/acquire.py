"""Run the existing isolated simulation with the passive dataset subscriber."""
import argparse
import shlex
import subprocess
import sys
import time
from pathlib import Path

from .importers import finalize_run
from .storage import read_json, safe_id, write_json


REPO = Path(__file__).resolve().parents[2]


def acquire(root, run_id, container_prefix, seed, steps, vehicles, spacing):
    run_id = safe_id(run_id)
    root = root.resolve()
    linux_root = "/repo/" + root.relative_to(REPO).as_posix()
    acquisition = root / "acquisitions" / run_id
    acquisition.mkdir(parents=True)
    linux_acquisition = linux_root + "/acquisitions/" + run_id
    ros = container_prefix + "-ros"
    meta = acquisition / "recorder-input.json"
    write_json(meta, {
        "scenario": "Gyrovia diagnostic derivative",
        "seed": seed,
        "planned_steps": steps,
        "simulation_tick_hz": 20,
        "configured_vehicles": vehicles,
        "traffic_configuration": {"departure_spacing_m": spacing},
        "sensor_type": "CARLA semantic LiDAR",
        "coordinate_convention": "Native perception contract v2, observer-relative ENU and ground ENU.",
    })
    recorder_args = [
        "python3", "-m", "scripts.exfmd_cp", "--root", linux_root, "record-ros",
        "--run-id", run_id, "--topic", "/carla/hero/perceived_objects=/carla/hero",
        "--metadata", linux_acquisition + "/" + meta.name,
    ]
    for vehicle in range(1, 4):
        recorder_args.extend(("--cpm-topic", f"/simulator/vehicle{vehicle}/cpm"))
    command = (
        "source /opt/ros/humble/setup.bash && cd /repo && "
        "echo $$ > " + shlex.quote(linux_acquisition + "/recorder.pid") + " && "
        "exec " + shlex.join(recorder_args)
    )
    log = acquisition / "recorder.log"
    with log.open("w", encoding="utf-8") as output:
        recorder = subprocess.Popen(["docker", "exec", ros, "bash", "-lc", command],
                                    stdout=output, stderr=subprocess.STDOUT)
        try:
            for _ in range(40):
                if recorder.poll() is not None:
                    raise RuntimeError(f"Passive recorder exited during startup. See {log}")
                if "Passive ROS subscriptions ready" in log.read_text(encoding="utf-8"):
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError(f"Passive recorder did not become ready. See {log}")
            subprocess.run([
                sys.executable, str(REPO / "scripts/cpm/live_run.py"), "--case", run_id,
                "--evidence-root", str(acquisition.parent), "--container-prefix", container_prefix,
                "--seed", str(seed), "--steps", str(steps), "--vehicles", str(vehicles),
                "--spacing-m", str(spacing), "--f2md", "--visual",
            ], cwd=REPO, check=True)
        finally:
            if recorder.poll() is None:
                pid_file = acquisition / "recorder.pid"
                if pid_file.is_file():
                    pid = str(int(pid_file.read_text()))
                    subprocess.run(["docker", "exec", ros, "kill", "-INT", pid], check=True)
                    recorder.wait(timeout=30)
                else:
                    recorder.terminate()
                    recorder.wait(timeout=10)
    capture = read_json(root / "metadata" / f"{run_id}.json")
    if recorder.returncode or not capture["capture_complete"] or not capture["capture_counts"]["perception"]:
        raise RuntimeError(f"Passive capture incomplete or empty. See {log}")
    counts = finalize_run(acquisition / "attempt-01", root, run_id)
    print(f"{run_id} captured {capture['capture_counts']}, finalized {counts}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--container-prefix", required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--steps", type=int, default=75)
    parser.add_argument("--vehicles", type=int, choices=(2, 3), default=3)
    parser.add_argument("--spacing-m", type=float, default=7)
    args = parser.parse_args()
    acquire(args.root, args.run_id, args.container_prefix, args.seed, args.steps, args.vehicles, args.spacing_m)


if __name__ == "__main__":
    main()
