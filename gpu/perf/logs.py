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

# Stable command IDs from the reims-vgpu wire ABI pinned by gpu/sources.lock.
COMMAND_NAMES = {
    513: "OBJECT_DESTROY",
    514: "HEAP_CREATE",
    515: "HEAP_OVER_HOST_MEMORY",
    516: "BUFFER_CREATE",
    517: "BUFFER_OVER_HOST_MEMORY",
    518: "BUFFER_AT_OFFSET",
    519: "TEXTURE_CREATE",
    520: "TEXTURE_FROM_BUFFER",
    521: "TEXTURE_FROM_IOSURFACE",
    522: "SAMPLER_CREATE",
    523: "DEPTH_STENCIL_CREATE",
    524: "LIBRARY_CREATE",
    525: "RENDER_PIPELINE_CREATE",
    526: "COMPUTE_PIPELINE_CREATE",
    527: "EVENT_CREATE",
    528: "SHARED_EVENT_CREATE",
    529: "FENCE_CREATE",
    530: "LIBRARY_FROM_REGION",
    531: "LIBRARY_LOOKUP",
    532: "BUFFER_DID_MODIFY_RANGE",
    533: "MANAGED_TEXTURE_CREATE",
    534: "TEXTURE_REPLACE_REGION",
    535: "TEXTURE_VIEW",
    536: "HEAP_TEXTURE_SIZE_AND_ALIGN",
    537: "ARGUMENT_LAYOUT",
    538: "SHARED_EVENT_SET_VALUE",
    539: "LINEAR_TEXTURE_FROM_BUFFER",
    540: "BUFFER_OVER_SURFACE_PAGES",
    541: "VIDEO_SESSION_CREATE",
    542: "BUFFER_OVER_PAGES",
    552: "ICB_CREATE",
    553: "ICB_WRITE",
    554: "HEAP_OVER_PAGES",
    555: "BUFFER_MANAGED_AT_OFFSET",
    556: "ICB_SLOTS",
    557: "MANAGED_BUFFER_CREATE",
    558: "MESH_RENDER_PIPELINE_CREATE",
    559: "SHARED_EVENT_NAME",
    560: "SHARED_EVENT_IMPORT",
    561: "SHARED_EVENT_UNNAME",
    562: "TEXTURE_DID_MODIFY_DATA",
    563: "RATE_MAP_CREATE",
    564: "RATE_MAP_RESET",
    565: "RATE_MAP_QUERY",
    566: "FUNCTION_HANDLE_CREATE",
    567: "FUNCTION_TABLE_CREATE",
    568: "FUNCTION_TABLE_SET",
    569: "DYNAMIC_LIBRARY_CREATE",
    570: "ICB_SLOTS_IN_PAGES",
    571: "BUFFER_ESCAPED",
    572: "HEAP_OVER_POOL",
    573: "PAGES_BUFFER_ADDRESS",
    574: "SHARED_TEXTURE_CREATE",
    575: "SHARED_TEXTURE_NAME",
    576: "SHARED_TEXTURE_IMPORT",
    577: "SHARED_TEXTURE_UNNAME",
}
SUBMIT_TYPE = re.compile(r"(?P<type>\d+):(?P<count>\d+)")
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

DEGRADATION_COUNTS = re.compile(
    r"(?P<timestamp>\d{4}-\d\d-\d\dT\S+) reims-vgpu: degradation counts: (?P<metrics>.*)"
)
DEGRADATION_METRIC = re.compile(r"(?P<name>[a-z0-9][a-z0-9-]*) (?P<value>\d+)")
PIPELINE_ANSWER_SEEDS = re.compile(
    r"pipeline answers: (?P<from_earlier_runs>\d+) from earlier runs, (?P<kept>\d+) kept"
)
PIPELINE_ANSWER_STORE = re.compile(
    r"kept pipeline answers: (?P<loaded>\d+) of earlier runs read from (?P<path>.+?)(?P<warning> \(it could not be written\))?$"
)
PIPELINE_ANSWER_STOPPED = re.compile(
    r"pipeline answers stopped at (?P<at>\d+) \(result (?P<result>-?\d+), count (?P<count>\d+)\)"
)
PIPELINE_ANSWER_WRITE_WARNING = re.compile(
    r"a kept pipeline answer could not be written to its file: it is kept in memory alone"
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
        "degradation_counts": [],
        "pipeline_answer_seeds": [],
        "pipeline_answer_store": [],
        "pipeline_answer_stopped": [],
        "pipeline_answer_warnings": [],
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
            submit_text = ""
            if "submits by type" in details:
                submit_text = details.split("submits by type", 1)[1].split(
                    "asleep for completions:", 1
                )[0]
            record["submits_by_type"] = []
            for item in SUBMIT_TYPE.finditer(submit_text):
                command_type = int(item.group("type"))
                record["submits_by_type"].append({
                    "type": command_type,
                    "name": COMMAND_NAMES.get(command_type, "UNKNOWN"),
                    "count": int(item.group("count")),
                })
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
            continue

        match = DEGRADATION_COUNTS.search(line)
        if match:
            metrics = {
                item.group("name"): int(item.group("value"))
                for item in DEGRADATION_METRIC.finditer(match.group("metrics"))
            }
            result["degradation_counts"].append({
                "timestamp": match.group("timestamp"),
                "metrics": metrics,
            })
            continue

        match = PIPELINE_ANSWER_SEEDS.search(line)
        if match:
            result["pipeline_answer_seeds"].append(_numbers(match))
            continue

        match = PIPELINE_ANSWER_STORE.search(line)
        if match:
            record = match.groupdict()
            record["loaded"] = int(record["loaded"])
            record["warning"] = bool(record["warning"])
            result["pipeline_answer_store"].append(record)
            continue

        match = PIPELINE_ANSWER_STOPPED.search(line)
        if match:
            result["pipeline_answer_stopped"].append(_numbers(match))
            continue

        if PIPELINE_ANSWER_WRITE_WARNING.search(line):
            result["pipeline_answer_warnings"].append(line)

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
            if r["submits_by_type"]:
                types = ", ".join(
                    f"{item['name']}={item['count']}" for item in r["submits_by_type"]
                )
                lines.append(f"    submitted message types: {types}")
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
    if data["pipeline_answer_store"] or data["pipeline_answer_seeds"] or data["pipeline_answer_stopped"] or data["pipeline_answer_warnings"]:
        lines.append("Persistent pipeline reflection answers:")
        for r in data["pipeline_answer_store"]:
            suffix = " (store not writable)" if r["warning"] else ""
            lines.append(f"  {r['loaded']} answers loaded from previous runs: {r['path']}{suffix}")
        for r in data["pipeline_answer_seeds"]:
            lines.append(
                f"  {r['from_earlier_runs']} answers from earlier runs seeded the host table; "
                f"{r['kept']} answers kept"
            )
        for r in data["pipeline_answer_stopped"]:
            lines.append(
                f"  seeding stopped at {r['at']} (result {r['result']}, reply count {r['count']})"
            )
        if data["pipeline_answer_warnings"]:
            lines.append("  WARNING: reflection answers could not be persisted and remain memory-only")
    if data["degradation_counts"]:
        latest = data["degradation_counts"][-1]["metrics"]
        lines.append("Pipeline and shader work (cumulative since process start):")
        replies = latest.get("pipeline-create-replies", 0)
        slow = latest.get("pipeline-create-replies-over-16ms", 0)
        max_reply = latest.get("pipeline-create-reply-max-ns", 0) / 1_000_000
        waiting = latest.get("pipeline-create-waiting-ns", 0) / 1_000_000_000
        lines.append(
            f"  {replies} pipeline replies; {slow} took at least 16 ms "
            f"({(slow * 100 / replies):.1f}% when replies exist); max {max_reply:.1f} ms; "
            f"pipeline-wait union {waiting:.2f} s"
            if replies else "  no pipeline-create replies recorded"
        )
        pipelines = latest.get("rt-pipelines-created", 0)
        create_ms = latest.get("rt-pipeline-creation-ns", 0) / 1_000_000
        translations = latest.get("rt-translations", 0)
        loaded = latest.get("rt-translations-loaded", 0)
        translate_ms = latest.get("rt-translation-ns", 0) / 1_000_000
        lines.append(
            f"  {pipelines} Vulkan pipelines created; {create_ms:.1f} ms in driver creation "
            f"({create_ms / pipelines:.1f} ms each when nonzero)"
            if pipelines else "  no Vulkan pipelines created"
        )
        lines.append(
            f"  {translations} shader modules translated; {loaded} kernel pipeline states loaded from cache; "
            f"{translate_ms:.1f} ms translator time"
        )
        render_records = latest.get("rt-render-records-read", 0)
        render_stale = latest.get("rt-render-records-stale", 0)
        render_translation_ms = latest.get("rt-render-translation-ns", 0) / 1_000_000
        fragment_lowerings = latest.get("rt-fragment-lowerings", 0)
        fragment_lowering_ms = latest.get("rt-fragment-lowering-ns", 0) / 1_000_000
        if render_records or render_stale:
            lines.append(
                f"  render reflection cache: {render_records} records reused; "
                f"{render_stale} stale records required re-translation"
            )
        if render_translation_ms or fragment_lowerings:
            lines.append(
                f"  render translation: {render_translation_ms:.1f} ms; "
                f"{fragment_lowerings} fragment functions lowered in {fragment_lowering_ms:.1f} ms"
            )
        render_makes = latest.get("rt-render-content-makes", 0)
        front_made = latest.get("rt-front-libraries-made", 0)
        front_found = latest.get("rt-front-libraries-found", 0)
        back_made = latest.get("rt-back-libraries-made", 0)
        back_found = latest.get("rt-back-libraries-found", 0)
        linked = latest.get("rt-pipelines-linked", 0)
        libraries = latest.get("rt-libraries-made", 0)
        if render_makes or front_made or back_made or linked:
            lines.append(
                f"  render pipeline builds: {render_makes} content makes; "
                f"front libraries {front_made} made/{front_found} reused; "
                f"back libraries {back_made} made/{back_found} reused; "
                f"{linked} links from {libraries} libraries"
            )
        cache_written = latest.get("rt-cache-bytes-written", 0)
        cache_dropped = latest.get("rt-cache-writes-dropped", 0)
        if cache_written or cache_dropped:
            lines.append(
                f"  runtime cache writes: {cache_written / 1024:.1f} KiB; "
                f"{cache_dropped} writes dropped under pressure"
            )
        unfinished = latest.get("rt-first-use-unfinished-waits", 0)
        unfinished_ms = latest.get("rt-first-use-unfinished-wait-ns", 0) / 1_000_000
        unfinished_max = latest.get("rt-first-use-unfinished-wait-max-ns", 0) / 1_000_000
        variant = latest.get("rt-first-use-variant-waits", 0)
        variant_ms = latest.get("rt-first-use-variant-wait-ns", 0) / 1_000_000
        variant_max = latest.get("rt-first-use-variant-wait-max-ns", 0) / 1_000_000
        if unfinished or variant:
            lines.append(
                f"  first-use waits: {unfinished} unfinished ({unfinished_ms:.1f} ms total, "
                f"{unfinished_max:.1f} ms max); {variant} variant ({variant_ms:.1f} ms total, "
                f"{variant_max:.1f} ms max)"
            )
        cache_bytes = latest.get("rt-pipeline-cache-bytes-most", 0)
        cache_replaced = latest.get("rt-pipeline-caches-replaced", 0)
        cache_skipped = latest.get("rt-pipeline-cache-writes-skipped", 0)
        cache_looks_skipped = latest.get("rt-pipeline-cache-looks-skipped", 0)
        lines.append(
            f"  VkPipelineCache peak observed: {cache_bytes / 1024:.1f} KiB; "
            f"{cache_replaced} replacements, {cache_skipped} over-cap writes skipped, "
            f"{cache_looks_skipped} reaper looks skipped"
        )
        before_seed = latest.get("rt-creations-before-seed", 0)
        if before_seed:
            lines.append(f"  {before_seed} Vulkan pipeline creations preceded cache seeding")
        memory = [
            ("rt-private-pool-bytes-most-at-take", "Private pool at take high-water", 1024 * 1024),
            ("rt-texture-block-held-bytes-most", "Texture blocks held peak", 1024 * 1024),
            ("rt-private-take-bytes-most", "Private blocks taken peak", 1024 * 1024),
            ("rt-host-bytes-most", "Runtime host memory peak", 1024 * 1024),
            ("rt-copied-live-most-kib", "Live copied buffers peak", 1024),
            ("rt-shared-flushed-bytes", "Shared memory flushed (cumulative)", 1024 * 1024),
        ]
        present_memory = [
            (label, latest[key] / divisor)
            for key, label, divisor in memory
            if latest.get(key, 0)
        ]
        if present_memory:
            lines.append("Memory and residency (different scopes; do not sum):")
            for label, mib in present_memory:
                lines.append(f"  {label}: {mib:.2f} MiB")
            if "rt-private-pool-bytes-most-at-take" in latest:
                lines.append(
                    "  note: Private-pool-at-take is sampled after Private-block takes; "
                    "it can miss a texture-only peak between takes"
                )
        flushes = latest.get("rt-shared-flushes", 0)
        flushed_bytes = latest.get("rt-shared-flushed-bytes", 0)
        flush_ns = latest.get("rt-shared-flush-ns")
        invalidates = latest.get("rt-shared-invalidates", 0)
        invalidated_bytes = latest.get("rt-shared-invalidated-bytes", 0)
        invalidate_ns = latest.get("rt-shared-invalidate-ns")
        coherence_failures = latest.get("rt-shared-coherence-failures", 0)
        if flushes or invalidates or coherence_failures:
            lines.append("Shared-memory coherence (non-coherent memory only):")
            if flushes:
                average_kib = flushed_bytes / flushes / 1024
                lines.append(
                    f"  {flushes} flush calls; {flushed_bytes / (1024 * 1024):.2f} MiB total; "
                    f"{average_kib:.1f} KiB/call"
                )
                if flush_ns is None:
                    lines.append("  flush-call duration was not recorded in this capture")
                else:
                    lines.append(
                        f"  time inside flush calls: {flush_ns / 1_000_000:.1f} ms "
                        f"({flush_ns / flushes / 1_000_000:.3f} ms/call)"
                    )
            if invalidates:
                average_mib = invalidated_bytes / invalidates / (1024 * 1024)
                lines.append(
                    f"  {invalidates} invalidate calls; "
                    f"{invalidated_bytes / (1024 * 1024):.2f} MiB total; "
                    f"{average_mib:.2f} MiB/call"
                )
                if invalidate_ns is None:
                    lines.append("  invalidate-call duration was not recorded in this capture")
                else:
                    lines.append(
                        f"  time inside invalidate calls: {invalidate_ns / 1_000_000:.1f} ms "
                        f"({invalidate_ns / invalidates / 1_000_000:.3f} ms/call)"
                    )
            if coherence_failures:
                lines.append(f"  coherence calls that failed: {coherence_failures}")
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
