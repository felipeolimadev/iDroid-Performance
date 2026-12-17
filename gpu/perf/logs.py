#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Normalize iDroid GPU-host and kernel profiling lines without conflating their clocks."""

import argparse
import json
import re
import sys
from pathlib import Path

NUMBER = r"(?:[0-9]+(?:\.[0-9]+)?)"
GPU_CALLS = re.compile(
    rf"gpu calls: (?P<count>\d+) in (?P<window_ms>\d+) ms took (?P<host_ms>{NUMBER}) ms "
    rf"\(longest (?P<longest_ms>{NUMBER})\); of them (?P<lifecycle_count>\d+) creates and destroys, "
    rf"(?P<lifecycle_ms>{NUMBER}) ms; host pid (?P<host_pid>\d+), longest selector "
    rf"(?P<longest_selector>0x[0-9a-fA-F]+), (?P<failed>\d+) failed"
)
CLIENT_CALLS = re.compile(
    rf"calls: (?P<client>[^:]+): (?P<count>\d+) in (?P<window_s>{NUMBER}) s, "
    rf"(?P<host_ms>{NUMBER}) ms here;(?P<details>.*)"
)
METHOD = re.compile(
    rf"(?P<op>\d+)/(?P<selector>0x[0-9a-fA-F]+):(?P<count>\d+)x(?P<host_ms>{NUMBER})ms"
)
GPU_EXECUTION = re.compile(
    rf"the GPU: (?P<client>.+?): (?P<buffers>\d+) command buffers in (?P<window_s>{NUMBER}) s, "
    rf"(?P<gpu_ms>{NUMBER}) ms of the GPU's time \(longest (?P<longest_ms>{NUMBER})\); "
    rf"posted (?P<posted>\d+) \((?P<posted_kib>\d+) KiB\): (?P<passes>\d+) render passes, "
    rf"(?P<draws>\d+) draws, (?P<blits>\d+) blit and (?P<compute_encoders>\d+) compute encoders, "
    rf"(?P<dispatches>\d+) dispatches"
)
DELIVERY = re.compile(
    rf"delivery \(an upper bound:.*?\): (?P<client>.+?): (?P<completions>\d+) completions over a "
    rf"(?P<window_s>{NUMBER}) s window, the GPU ran (?P<gpu_ms>{NUMBER}) ms of them,.*?"
    rf"p50 (?P<p50>\d+) ms, p95 (?P<p95>\d+) ms, p99 (?P<p99>\d+) ms, "
    rf"max (?P<max>\d+) ms, mean (?P<mean>\d+) ms"
)


def _numbers(match, integer=()):
    values = match.groupdict()
    for key, value in values.items():
        if value is None:
            continue
        if key in integer:
            values[key] = int(value, 16) if key.endswith("_hex") else int(value)
        elif key in ("selector", "longest_selector"):
            values[key] = int(value, 16)
        elif value.isdigit():
            values[key] = int(value)
        else:
            try:
                values[key] = float(value)
            except ValueError:
                pass
    return values


def parse(lines):
    """Return separate records for host calls, GPU execution and completion delivery."""
    result = {
        "kernel_gpu_calls": [],
        "client_calls": [],
        "gpu_execution": [],
        "completion_delivery": [],
    }
    for raw in lines:
        line = raw.strip()
        match = GPU_CALLS.search(line)
        if match:
            result["kernel_gpu_calls"].append(_numbers(match))
            continue

        match = CLIENT_CALLS.search(line)
        if match:
            record = _numbers(match)
            details = record.pop("details")
            normal, marker, asleep = details.partition("asleep for completions:")
            record["methods"] = []
            for wait_only, section in ((False, normal), (True, asleep if marker else "")):
                for method in METHOD.finditer(section):
                    item = _numbers(method)
                    item["kind"] = (
                        "object_lifecycle" if item["selector"] == 0x105
                        else "completion_wait" if wait_only
                        else "method"
                    )
                    item["wait_only"] = wait_only
                    record["methods"].append(item)
            result["client_calls"].append(record)
            continue

        match = GPU_EXECUTION.search(line)
        if match:
            result["gpu_execution"].append(_numbers(match))
            continue

        match = DELIVERY.search(line)
        if match:
            record = _numbers(match)
            record["is_upper_bound"] = True
            result["completion_delivery"].append(record)

    return result


def format_report(data):
    lines = ["iDroid GPU profile"]
    if data["kernel_gpu_calls"]:
        lines.append("Host-side kernel bridge calls:")
        for r in data["kernel_gpu_calls"]:
            lines.append(
                f"  {r['count']} calls / {r['window_ms']} ms window; "
                f"{r['host_ms']:.1f} ms in host round trips; "
                f"{r['lifecycle_count']} object create/destroy calls: {r['lifecycle_ms']:.1f} ms; "
                f"longest {r['longest_ms']:.1f} ms; {r['failed']} failed"
            )
    if data["client_calls"]:
        lines.append("Per-client host method calls:")
        for r in data["client_calls"]:
            lines.append(
                f"  {r['client']}: {r['count']} calls / {r['window_s']:.2f} s; "
                f"{r['host_ms']:.1f} ms in host handlers"
            )
            for method in r["methods"]:
                kind = method["kind"].replace("_", " ")
                lines.append(
                    f"    op {method['op']} selector 0x{method['selector']:x}: "
                    f"{method['count']} calls, {method['host_ms']:.1f} ms ({kind})"
                )
    if data["gpu_execution"]:
        lines.append("Actual GPU execution:")
        for r in data["gpu_execution"]:
            lines.append(
                f"  {r['client']}: {r['buffers']} command buffers / {r['window_s']:.2f} s; "
                f"{r['gpu_ms']:.1f} ms GPU time; longest {r['longest_ms']:.1f} ms; "
                f"{r['passes']} passes, {r['draws']} draws"
            )
    if data["completion_delivery"]:
        lines.append("Completion observation delay (upper bound):")
        for r in data["completion_delivery"]:
            lines.append(
                f"  {r['client']}: p50 {r['p50']} ms, p95 {r['p95']} ms, "
                f"p99 {r['p99']} ms, max {r['max']} ms, mean {r['mean']} ms"
            )
    total = sum(len(records) for records in data.values())
    if not total:
        lines.append("No recognized iDroid GPU profiling records.")
    lines.append(
        "Note: host-call time, GPU execution time and completion-delivery delay are different "
        "measurements. Their windows can overlap; do not add them or treat selector 0x105 as GPU time."
    )
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", help="logcat or gpu-host log file; use - for stdin")
    parser.add_argument("--json", metavar="FILE", help="write normalized records as JSON")
    args = parser.parse_args(argv)
    try:
        if args.log == "-":
            data = parse(sys.stdin)
        else:
            data = parse(Path(args.log).read_text(encoding="utf-8", errors="replace").splitlines())
    except OSError as error:
        parser.exit(2, f"gpu profile: {error}\n")
    print(format_report(data))
    if args.json:
        try:
            Path(args.json).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        except OSError as error:
            parser.exit(2, f"gpu profile: {error}\n")
    if not any(data.values()):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
