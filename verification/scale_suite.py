"""Run installed Studio workloads in fresh interpreters and retain every measurement."""

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
from pathlib import Path


def peak_bytes():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("size", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak", ctypes.c_size_t),
                ("other", ctypes.c_size_t * 7),
            ]

        data = Counters()
        data.size = ctypes.sizeof(data)
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            wintypes.HANDLE(-1), ctypes.byref(data), data.size
        ):
            raise ctypes.WinError()
        return data.peak
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("cases", nargs="+")
    parser.add_argument("--repeat", type=int, default=5)
    args = parser.parse_args()
    runner = Path(__file__).with_name("studio_benchmark.py")
    failed = False
    with args.output.open("x", encoding="utf-8") as stream:
        for name in args.cases:
            elapsed, peaks = [], []
            for i in range(args.repeat):
                proc = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        str(
                            runner.with_name("trades006.py")
                            if name.startswith("trade-")
                            else runner
                        ),
                        "--case",
                        name,
                    ],
                    capture_output=True,
                    text=True,
                )
                try:
                    record = json.loads(proc.stdout)
                except ValueError:
                    record = dict(case=name, status="error", message=proc.stderr[-2000:])
                record.update(
                    trial=i + 1,
                    returncode=proc.returncode,
                    cpu=platform.processor(),
                    logical_processors=os.cpu_count(),
                )
                print(json.dumps(record, allow_nan=False), file=stream, flush=True)
                if record.get("peak_bytes"):
                    peaks.append(record["peak_bytes"])
                if not proc.returncode and record.get("status") == "success":
                    elapsed.append(record["elapsed_s"])
                else:
                    print(name, record.get("code", record.get("message")), flush=True)
            print(
                name,
                len(elapsed),
                elapsed and (min(elapsed), statistics.median(elapsed), max(elapsed)),
                max(peaks, default=None),
                flush=True,
            )
            target = {
                "trade-image": 30,
                "trade-robustness": 120,
                "trade-regional": 360,
                "walker35": 30,
                "regional": 120,
                "regional480": 120,
                "regional-both": 120,
                "robustness25": 600,
            }.get(name)
            if name != "stress" and (
                len(elapsed) != args.repeat
                or len(peaks) != args.repeat
                or max(peaks) > 2 * 1024**3
                or (target and statistics.median(elapsed) > target)
            ):
                failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
