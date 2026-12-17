# iDroid Performance — Universal optimization plan

Initial audit baseline: upstream tiann/iDroid 2e6f972b6bfc44829810791c7defd14899d385cc. Latest synchronized upstream: e8f8d3c0f891f1e9f5610ba3733294df0a3aa63c (2026-12-17); fork-only performance work and patch series are retained on main.
Scope: all supported ARM64 Android/Linux hosts, not one phone or one GPU.
The official upstream is the compatibility reference. Preserve GPL-3.0-or-later, DCO,
clean-room rules, sandbox, guest ABI, graphics correctness and user data. No firmware,
Apple binaries or keys in the repository, caches or release artifacts.

## R00 architecture audit

- ikernel maps Mach-O/dyld and executes ARM64 guest code natively. Guest SVC calls
  trap via seccomp/SIGSYS; kernel/trap.cpp dispatches Mach/BSD, while shared arena
  implements ports, processes, memory, events and IOSurfaces.
- Guest Metal bundle -> IOKit -> kernel/gpu.cpp -> Unix socket -> gpu/host/gpu-host.cpp
  -> reims-vgpu -> metal2vulkan -> Vulkan. Command/control rings, asynchronous
  submissions, shared surfaces and display AHardwareBuffer relay already exist.
- gpu/sources.lock pins both upstream GPU libraries. Changes belong in patch series,
  not vendored work/build trees. Existing fixes include batching, deferred pipelines,
  direct host imports, noncoherent memory management, attachment reads and cache.
- ADPF and CPU affinity are already capability-aware (gpu/host/frame_hint.hpp,
  gpu_perf.hpp); do not duplicate or indiscriminately pin threads.
- fwprep (Go) prepares firmware and dyld cache. Setup time, boot time and steady-state
  performance are separate measurements. Preserve resume and integrity checks.
- APK is Java/JNI plus native components, not Gradle. Existing apk.yml/test.yml use
  Ubuntu and a custom xcode-27 runner (Xcode 27.2). Fork has no registered runner at
  R00. Hosted macOS SDK availability must be probed, not assumed.
- Existing guest benchmark (tests/guest/bench.c, scripts/bench-compare.py) compares
  builds alternately on ARM64 Linux; existing GPU test/perf scripts cover presentation,
  pass sampling and Metal correctness. Extend rather than reinvent them.

## Evidence, not conclusions

One previous POCO run used system Vulkan and GPU backboardd, 780x1696. A one-second
window reported 84.8 ms of compositor GPU command-buffer time and 409.4 ms summed
selector 0x105 call time, plus a completion-delivery maximum of 55 ms. Source audit
of pinned reims-vgpu 35ae0d8 confirms 0x105 is kRgfxAccelMethodSubmit: one object
create/destroy lifecycle message and its answer, not a queue command-buffer submit
and not GPU execution. That elapsed time includes the guest-to-host method round trip
and host handler; concurrent call durations can overlap. Actual GPU execution is
reported separately by gpu-host's note_gpu_time; completion observation delay is
reported by note_delivery. These uncontrolled logs are a lead, not a baseline,
utilization estimate or proof of a bottleneck on other devices. The installed build
differs from R00. No universal speedup has been measured.

## Existing profiling before adding new instrumentation

- kernel/gpu.cpp records per-second host-method call totals when frame logging is
  enabled. Selector 0x105 is the single object create/destroy lifecycle method,
  not command-buffer submission. The measurement includes the host round trip.
- gpu-host -v already reports command-buffer GPU execution (note_gpu_time) and
  completion observation delay (note_delivery, p50/p95/p99/max). The latter is
  explicitly an upper bound because command buffers may be split across encoders.
- --trace records command-buffer contents and detailed draw information;
  --trace-frames records display pipeline stages. Both are opt-in diagnostic
  modes and should be used only for short, targeted captures because they add work.
- P1 should first normalize and correlate these existing measurements. The
  portable parser is gpu/perf/logs.py; it keeps host round trips, host handler
  time, actual GPU execution, completion-delivery upper bounds and cumulative
  reims-vgpu degradation counters in separate records. It also decodes
  Submit-message type IDs, persistent pipeline-answer cache hits/failures, render
  reflection-record reads/stales, render translation and fragment-lowering time,
  pipeline-library reuse, runtime cache-write pressure, and memory/residency
  high-water marks plus cumulative shared-memory flush bytes. It labels these
  counters as separate scopes and never adds overlapping memory gauges. The
  parser keeps kernel translation-cache hits separate from render
  reflection-cache hits.
  Run it with:
  python3 gpu/perf/logs.py logcat.txt --json profile.json
  or pipe adb logcat into it with '-' as the input path. Add new counters only
  where an identified stage is currently unobservable; normal runs must not gain
  per-call clocks, allocations or contended locks merely for profiling.

## Pipeline-cost evidence and next hypothesis

A single uncontrolled device capture (not a cross-device benchmark) reported:
- 8,462 pipeline-create replies; 656 (7.8%) took at least 16 ms; maximum 670 ms.
  The union of intervals with any pipeline create waiting was 48.9 s; summed
  per-request reply latency was 55.2 s (overlapping requests).
- 295 actual Vulkan pipelines created, with 48.6 s cumulative driver creation
  time. Separately, 1,574 shader modules were translated in 35.9 s; 158 kernel
  pipeline states were loaded from the translation cache. This is not a global
  shader-cache hit rate: render reflection records have separate counters
  (rt-render-records-read and rt-render-records-stale), which the first report
  had not yet surfaced. These counters are cumulative since process start, not
  per-second rates.
- First-use waits: 12 unfinished-pipeline waits totalling 1.44 s (maximum 307 ms),
  and 3 variant waits totalling 1.55 s (maximum 760 ms).
- The Vulkan pipeline cache peaked at 1.1 MiB, with no recorded replacement or
  over-cap write. Do not increase cache capacity based on this capture.
- 8,276 COMPUTE_PIPELINE_CREATE submit messages are requests, not 8,276 unique
  Vulkan compilations. The runtime created 295 Vulkan pipelines in the same
  session; request count and actual pipeline creation must remain distinct.

The graphics path has four distinct persistent data layers: shader lowerings,
render reflection records, Vulkan driver pipeline binaries, and the kext's Metal
pipeline-answer/reflection table. The Vulkan driver cache already persists
vkGetPipelineCacheData blobs under DeviceOptions::pipeline_cache_dir, which
the Vulkan backend sets to the user's cache directory. Each blob is named by the
entire 32-byte Vulkan pipeline-cache header, including the driver's
pipelineCacheUUID; incompatible device/driver headers therefore do not share
blobs. Its reaper seeds asynchronously, writes after quiet/idle growth and on
quiesce/drop, retains up to four blobs, and bounds one cache at 256 MiB. Do not
add a second driver-cache persistence mechanism.
On Android, Gpu.java starts the host with HOME set to its app-private gpu
directory and XDG_CACHE_HOME set to that directory's .cache child, so
user_cache_directory() resolves to the same app-private cache root across
launches without depending on an ambient shell HOME.

The lowerings and render records are separate files in the translation store:
their keys include the translator profile fingerprint and semantics version,
and the default store cap is 128 MiB. The remaining cross-run gap was the kext's
pipeline-answer table: Vulkan GpuDevice previously inherited
pipeline_answers_identity()'s default None. The implemented versioned identity
now includes full device UUID, pipelineCacheUUID, vendor/device IDs, driver and
API versions, translator profile fingerprint, SEMANTICS_VERSION,
ARTIFACT_FORMAT_VERSION and RUNTIME_VERSION. PipelineAnswers::open additionally
binds the host executable and the loaded image containing the library. This
matters on Android because gpu-host dynamically loads libreims_vgpu.so:
current_exe() alone names only libgpuhost.so and would miss a library-only
update. The Unix build identity now uses dladdr to fingerprint both files;
statically linked hosts resolve both to the same executable. The cache refuses
persistence when either stable Vulkan UUID is unavailable or the profile
fingerprint is not 32 bytes. This stores reflection answers, not compiled
VkPipeline binaries; it must not be credited with eliminating driver compilation
or first-use waits.

The next experiment must compare matched cold/warm launches and report separately:
prior-run pipeline answers loaded, host seed count, render records read/stale,
kernel lowerings loaded, Vulkan cache creations-before-seed, actual VkPipeline
creation time, and first-use waits. A single old-device capture had no nonzero
creations-before-seed counter and showed 295 Vulkan pipelines / 48.6 s cumulative
driver creation, but it predates the new persistent reflection identity and is
not a valid before/after result.

The same single capture's memory counters were: Private pool at take high-water
352 MiB, texture blocks held 128 MiB, Private blocks taken 50 MiB, runtime host
memory 80 MiB, live copied buffers 17.25 MiB, and 1,124.02 MiB of cumulative
Shared-memory flushes. These values have different scopes and sampling windows;
they are not additive and are not process RSS. The Private-pool-at-take metric
is sampled after Private-block takes and can miss a texture-only peak between
takes. This is a diagnostic baseline from one workload, not a device-specific
budget or a reason to tune the system only for that phone.

That capture also had 1,651 Shared-memory flush calls averaging 697.2 KiB
each, and 8 invalidates covering 112.18 MiB. Its build predates the
shared_flush_nanos/shared_invalidate_nanos counters, so the time spent inside
the driver is unknown. Newer builds report both call counts and driver time;
do not optimize this mandatory non-coherent-memory path until that timing and
the flush-point breakdown show a meaningful cost.

## Work queue

| ID | Experiment | Measure / decision |
| --- | --- | --- |
| P0 | Establish CI preflight, reproducible baseline, metadata and artifact provenance | exact toolchain and firmware version, cold/warm data, failure modes, baseline run; cross-compile the Android arm64 GPU runtime/host (first build passed; revalidate the loaded-library identity patch); resolve the macOS Xcode runner and signing for the full guest bundle |
| P1 | Profile host/guest boundary, CPU contention, stalls | per-selector/type counts and timing, p50/p95/p99 frame gaps, separate pipeline waits, GPU and present times; low overhead when tracing off |
| P2 | Reduce synchronous GPU work and queue contention | inspect Submit/SubmitBatch, object lifetime and cache-hit queries; optimize only proven hot paths; preserve fences, ordering, errors |
| P3 | Shader/pipeline lifetime and caches | cache hit rates, cold/warm creation and first-use stalls, memory/disk limits and invalidation; no proprietary blobs in CI artifacts |
| P4 | Vulkan render pass/attachment and memory optimizations | capability-based rules, preserve load/store semantics, barriers and color; compare pixel fixtures and metalblur/metalfetch/metaltri |
| P5 | ikernel hot paths, Mach IPC, VM, scheduling | bench.c and targeted microbenchmarks; differential ABI tests; no weakening seccomp, sandbox, memory protections or guest semantics |
| P6 | Adaptive resource budgets, allocation pools, foreground/background behavior | RSS/PSS, allocation counts, cold/warm boot, idle CPU; avoid unconditional service removal, preserve notifications and functionality |
| P7 | Toolchain experiments: LTO/PGO | controlled size/time comparisons, reproducible profiles, fallback portable release; no device-specific instruction requirements |
| P8 | Driver portability and final qualification | system Vulkan primary; optional PanVK/Turnip only when justified; test Adreno/Mali/PowerVR where hardware is available, document untested paths |

Dependencies: P0 -> P1 before functional performance changes; P2-P7 prioritized
by measured costs rather than fixed order. P8 runs throughout. No blind removal of
barriers, disabling of correctness checks or lowering of graphics quality.

## Benchmark protocol and acceptance

- Pin source SHAs, compiler/NDK/Xcode, firmware build, driver, CPU/kernel,
  resolution, refresh, settings, workloads, thermal state and run duration.
- Compare baseline and candidate on the same hardware, interleaved, warmed and
  repeated (10 paired rounds for kernel where feasible, >=5 matched GPU runs).
  Report median and p95/p99, sample counts, spread, rejected runs and reason.
- Separate first boot, warm boot, steady idle, Home/Today/App Library, Settings
  scroll, app launch, Metal test scenes, and memory pressure. Never compare idle
  frame counters as interactive FPS. Record display cadence vs GPU completion.
- CI: upstream test.yml, ABI vs XNU recorded fixtures, gpu-patches.yml, host/unit
  tests and firmware preparation tests; guest benchmark on ARM64 Linux where
  supported. CI timings do not certify device FPS.
- Physical hardware: baseline and candidate on same resolution and refresh,
  stable thermal range, no unrelated background work. Use gpu/perf/app-drag.sh,
  present.py/gaps.py, CPU/PSS and GPU-host logs; extra tests only with permission.
- Correctness gate: no known new crashes, ABI/test regressions or corrupted images;
  deterministic exact pixel tests or documented existing numerical tolerance.
  Test fallback paths, concurrent queues, memory pressure and cold caches.
- Proposed performance gate: repeatable >=5% gain in targeted median or tail
  latency outside noise, no >5% reproducible regression in comparable critical
  workloads, no unjustified memory/energy increase. Upstream bench-compare.py's
  15% default is a coarse guard, not evidence of a win. If results conflict,
  investigate; label unvalidated hardware rather than declaring global success.
- Goal is lower work per frame and better sustained responsiveness at unchanged
  quality. 60/90/120 Hz are targets only, not promises. Completion is evidence-
  based: baseline, accepted improvements, documented limits and reproducible APK.

## CI/release

Use GitHub-hosted Linux x64 for Android builds and ARM64 Linux for host/guest
tests. Probe hosted macOS separately with the manual iOS SDK probe workflow for
the required Xcode 27.2/iPhoneOS 27.x SDK; choose a compatible image or explicitly
arrange a runner. The portable Linux preflight must not wait on macOS capacity.
Do not run inherited AI/review or issue publishing workflows for this fork without a reason. Keep permissions
minimal. Build/release only with own persistent signing key; never overwrite the
official app or uninstall it without explicit approval. Decide package/update
identity before distributing APK; preserve existing installations and firmware.
No firmware in source, Actions artifacts, caches or Releases. Publish signed APK
and SHA256, changelog and benchmark summary to Releases when qualified. No secrets
in files or logs. Do not enable costly recurring workflows by default.


## Xcode-free Android candidate APK

The upstream v0.10 release is a pinned guest-asset donor for validation only:
tag commit e8f8d3c0f891f1e9f5610ba3733294df0a3aa63c, APK SHA-256
fe09ed677e39ade857a7fcdc4a50fac3e3dc64bb1caf2463c54512341d35998c. Its
wire-version-3 GPU bundle and companion guest assets match the current upstream
source baseline. scripts/extract-upstream-apk-assets.py extracts only the
required, whitelisted files and preserves their modes. The optional
build_apk_candidate input in performance-preflight.yml combines those pinned
assets with the newly cross-compiled Android GPU runtime and current app source,
then produces a debug-signed APK. This bypasses the unavailable Xcode runner for
performance testing; it is not a fully source-rebuilt guest bundle or a signed
update to the upstream installation. Never install it over the user's existing
app without explicit approval.


## Cross-device acceptance matrix

The Poco capture is a diagnostic baseline, not the optimization target. The
Android runtime is built for generic aarch64-linux-android and must not gain
model-specific tuning. Validate by runtime capabilities and representative
driver families:

- Mali with the platform Vulkan driver.
- Adreno with the platform driver and, where supported, Turnip.
- A lower-memory ARM64 device to expose cache and allocation pressure.
- PowerVR or another Vulkan implementation when a test device is available.

For each device, use the same reproducible scene/workload and collect at least
three cold and three warm runs. Compare medians and p95/p99, not a single best
run. Record pipeline-answer cache loads/seeds, Vulkan pipeline creation and
first-use waits, shader translation/cache hits, shared-memory flush/invalidate
counts and time, frame gaps/delivery, and memory high-water marks. Confirm that
a driver/runtime update invalidates incompatible caches and that different
device UUIDs never share answers. Accept an optimization only when it preserves
correctness and improves the same workload across more than one GPU family
without unbounded memory or disk growth.
