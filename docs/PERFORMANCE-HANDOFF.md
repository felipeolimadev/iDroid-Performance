# iDroid Performance — Continue protocol

Current phase: P1 / controlled cold-warm pipeline-answer cache validation. Portable preflight passed (19 parser tests, x64 host build/tests and ARM64 correctness); both GPU patch series passed; the lightweight parser workflow passed 19/19 tests. The iOS SDK probe remains queued on macos-latest. No APK has been rebuilt or installed, no cold/warm device comparison has been captured, and no performance gain is claimed. SentinelX and the connected device were offline at the last check; resume device work when they reconnect.
Repository: felipeolimadev/iDroid-Performance; upstream: tiann/iDroid.
Authorized branch: main only. No additional branches without Felipe's express
authorization. No pushes to upstream. Public fork of public GPL project.
Read AGENTS.md, CONTRIBUTING.md, docs/PERFORMANCE-PLAN.md, this handoff, and relevant
architecture/GPU docs before working. Check HEAD and previous results first.

A standalone "Continue" means execute the next bounded round now, not promise
background work. Inspect evidence, choose one high-value task, implement only
what is justified, run relevant tests/CI, record measured results and limitations,
and commit with DCO sign-off to main. Keep one coherent commit per round when
practical. Do not repeat verified work. If CI is running, inspect it on a later
round; do not mark unverified results as passed. Report commit SHA, links,
changed files, tests, remaining blockers and next task. Do not delete user data,
change signing, install over official iDroid or upload personal logs without
explicit approval. Use devices only for validation; no device-specific product
optimization without evidence of need. Do not confuse one phone with generality.

R00: fork created at upstream 2e6f972; source paths and benchmark strategy audited.
The original app uses custom runner xcode-27; the fork has no registered runner.
Next: P0 runner/toolchain preflight, CI baseline and provenance; do not modify
rendering or kernel until profiling plan is established. P1 next after baseline.
See PERFORMANCE-PLAN.md for gates and work queue.

R01: add manually dispatched Performance preflight workflow. It builds unchanged
ikernel and host tests on x86 Ubuntu with pinned NDK, runs the existing GPU
timestamp parser tests and runs host tests on ARM64 Linux. A separate macOS job
probes actual Xcode 27.2/iPhoneOS SDK availability; a warning means APK build is
not yet qualified. Collect evidence artifacts; no firmware or secrets.
Inherited upstream workflows temporarily disabled at repository level to avoid
accidental signing, automated issue/PR actions and redundant builds. Their files
remain intact; re-enable only relevant test/APK workflows after adaptation.
Next round: inspect preflight results, resolve any failures, establish numeric
guest benchmark and baseline APK plan; no measured speedups yet.

R02: the first Actions preflight exposed an upstream regression in
kernel/ipc.cpp::mk_timer_arm: it still referenced g_timers_all, which
4df1fb8 had replaced with the ordered-list state (g_timers_by_id and
kRebuildTimers). This also omitted the required out-of-order insertion path
for a timer moved into this process with mach_port_insert_right.
The fix mirrors the established insertion rule: if a rebuild is pending, leave
the list alone; otherwise append only when the ID preserves ordering, or request
a full table rebuild. Added a cross-process regression test that overflows and
rebuilds the parent's timer list, then transfers an older timer from a child and
verifies it fires after arming. Native ARM64 host msgtest passed in the VM,
including all existing checks and the new regression. Full NDK/Actions build is
pending. The local host lacks the pinned NDK, so the complete local test suite
could not be built there; Actions is the authoritative full cross-build.
Next: run the updated preflight, inspect ARM64 suite and Xcode probe, then move
to P1 instrumentation only after the base compiles and tests.

R03: ARM64 host validation exposed a separate EV_RECEIPT conformance bug in
kernel/kevent.cpp. The normal kevent/kevent_qos receipt path copied the input
change flags into the returned event and ORed EV_ERROR; Darwin receipts must
return EV_ERROR alone with data set to the errno (zero on success). Updated the
receipt flags and expanded keventidletest to cover both the 48-byte kevent64
and 72-byte kevent_qos paths, including disabled timer add and delete receipts.
The special workloop-collect error path is intentionally unchanged. Native
ARM64 CI is to be rerun before marking P0 complete.

R03 CI adjustment: split the optional macOS/Xcode SDK probe into its own manual
workflow (ios-sdk-probe.yml). macOS queue capacity must not hold the portable
Linux build and ARM64 correctness run open. performance-preflight now covers
only Ubuntu x64 cross-build and Ubuntu ARM64 host correctness. The previous run
built successfully but failed only keventidletest's EV_RECEIPT assertions; the
native ARM64 reproducer passes after R03's fix. Re-run the split preflight on
the latest commit before P0 is complete.

R04: the ARM64 suite progressed past the fixed kevent receipts but stopped in
workqtest. The test used positional Registration aggregates from before
dispatchqueue_offset was added; tsd_offset and mach_thread_self_offset silently
shifted, so the test itself wrote/read the wrong TSD slot (observed tsd_port=0).
Replaced all four positional initializers with one named-field helper that sets
the intended TSD layout explicitly. This is a test-harness correction, not a
runtime behavior change. Rebuild and run workqtest locally, then rerun the full
Actions ARM64 suite. P0 remains open until it passes.

R05: added gpu/perf/logs.py to normalize the existing profiling lines into
separate host round-trip, per-client host-handler, GPU execution and completion
delivery records. It explicitly classifies selector 0x105 as object lifecycle,
marks delivery as an upper bound, and warns that overlapping measurement windows
must not be added. Added four parser/report regression tests; all 16 gpu/perf
unit tests pass. Existing Performance preflight automatically runs this suite.
Next: capture a controlled reference workload, use the parser to separate stages,
and create the guest benchmark path. The iOS SDK probe is still queued on
macos-latest; this is a separate build/benchmark dependency, not a Linux test
failure. No runtime performance change has been made yet.

R06/R07: extended gpu/perf/logs.py to parse Submit message type counts and
cumulative reims-vgpu degradation counters; 17/17 gpu/perf tests pass. A single
uncontrolled device capture reported 8,462 pipeline-create replies (656 >=16ms,
670ms max), 295 actual Vulkan pipelines created in 48.6s cumulative driver time,
1,574 shader translations in 35.9s (158 loaded from cache), 12 first-use
unfinished waits (1.44s total, 307ms max), and 3 first-use variant waits (1.55s
total, 760ms max). VkPipelineCache peaked at 1.1MiB with no cap/replacement
events. 8,276 COMPUTE_PIPELINE_CREATE messages are requests, not unique Vulkan
pipeline compilations. These are cumulative counters from one uncontrolled
session, not universal benchmark results.

R08 source finding: GpuDevice::pipeline_answers_identity defaults to None in
core/platform/device.rs, and rt_platform::RtDevice does not override it.
PipelineAnswers::open persists reflection answers only when a stable platform
identity and runtime build identity are both available. Therefore the Vulkan
backend currently has no cross-run pipeline-answer cache; gpu-host reported
zero answers from earlier runs. The next implementation should return a
versioned, conservative identity from device UUID, pipelineCacheUUID,
vendor/device IDs, driver version and API version, only when both UUIDs are
nonzero. library_build() already supplies the runtime artifact/build identity.
This cache is reflection answers, not the driver's compiled VkPipeline cache.
Add identity mismatch tests and run the GPU patch-series workflow. Then compare
cold/warm runs before claiming a gain. A second physical-device launch was not
forced because ChatGPT was foreground on the connected phone; avoid interrupting
the user's active app for a warm-cache experiment.

R09: implemented the Vulkan pipeline-answer identity in the reims-vgpu working
copy and exported it as
gpu/patches/reims-vgpu/vulkan-persist-pipeline-answers-by-device-and-driver.patch.
The identity is versioned and includes full device UUID, pipelineCacheUUID,
vendor/device IDs, driver version and Vulkan API version. It returns None if
either UUID is zero, avoiding unsafe cross-device/driver reuse. PipelineAnswers
continues to combine this platform identity with the host runtime build identity.
Added tests for identity changes and missing UUID fallback. The source working
copy matches the exported patch series. the GPU patch workflow compiled the complete reims-vgpu series, including this identity patch. No runtime performance gain is claimed until
cold/warm device measurements verify it.

R10: merged the nine upstream commits through tiann/iDroid fab2805 into the
fork (merge commit 82e4b8f87ae1ca9e49f406e8878d5b60a1c6e6e8), preserving the
local timer-ordering fix and the new GPU cache patch. Resolved the IPC timer
overlap by retaining upstream's recv_task == current-task guard and using the
ordered track_timer helper. The upstream IPC receive-port accounting and
notification fixes, app/file metadata changes, fwprep launch-event handling,
and metallib AIR reflection patch are retained. Performance preflight passed
on the merge commit, including x64 host tests/build and ARM64 correctness.
Both reims-vgpu and metal2vulkan patch-series compilation passed in GPU
patches run 50038325124. The iOS SDK probe on macos-latest remains queued.
No APK/device install was attempted.


R11: extended gpu/perf/logs.py to extract both levels of the pipeline reflection
answer cache: Rust store reads (kept pipeline answers: N of earlier runs...)
and host seed counts (pipeline answers: N from earlier runs, M kept). It also
reports partial seeding failures and non-writable store warnings. This closes the
measurement gap needed for the cold/warm persistence experiment; it does not
claim a performance win. Regression suite passes 19/19 tests. Performance
preflight on commit 6653280 passed, including the parser suite, x64 host build/
tests and ARM64 correctness. Next: capture two launches of the same workload
with the new build and compare prior-run answer counts, first-use waits,
translation counts, and driver pipeline creation. Keep cache data scoped by
device/driver/runtime identity; never share across incompatible devices.

R12: audited the pinned reims-vgpu metric definitions. rt-translations-loaded
counts kernel pipeline states loaded from the cache; render reflection-record
hits and stale records are separate counters (rt-render-records-read/stale).
Render translation time and fragment lowerings also have separate counters.
Extended gpu/perf/logs.py to report those separately, plus render pipeline-library
reuse and runtime cache-write pressure. Updated the regression fixture and
added .github/workflows/perf-parser-tests.yml, a lightweight push/PR workflow
that runs only parser tests and syntax/CLI checks when gpu/perf changes.
The workflow passed 19/19 tests and syntax/CLI checks in run 50040173975.
This is instrumentation and CI only, not a runtime performance change. Next:
capture matched cold/warm launches with a newly built APK and compare render
record reads/stales, kernel translation loads, first-use waits, pipeline
creation and cache-write pressure. Do not infer a cache hit rate from
rt-translations-loaded alone.


R13: synchronized the fork with upstream tiann/iDroid e8f8d3c0f891f1e9f5610ba3733294df0a3aa63c, preserving fork-only profiling, CI and Vulkan cache work. This brings in substantial upstream GPU/kernel/boot optimizations, including Mali AFBC/Shared-heap handling, render-pass and memoryless-store reductions, queue/sync improvements, and lower boot CPU/memory work. The Vulkan pipeline-answer identity is now additionally scoped by the translator profile fingerprint and SEMANTICS_VERSION, ARTIFACT_FORMAT_VERSION and RUNTIME_VERSION, alongside Vulkan device/driver UUIDs and the separate host-library build identity. The follow-up patch was regenerated from the canonical source working copy after its context was found to omit one blank line; subsequent commits on fork/main record the patch-context and hunk-count corrections.

Upstream review also corrected a fork regression: the local EV_RECEIPT change had cleared the input change flags, but current upstream's XNU-compatible tests require EV_ADD/EV_DISABLE/EV_DELETE to be retained with EV_ERROR. Restored e.flags |= EV_ERROR and changed the additional kevent_qos regression assertions to expect the same receipt shape. This is ABI correctness, not a performance optimization. The Poco diagnostic MCP has reconnected. The available device log is still from the pre-identity build: it reports "pipeline answers: 0 from earlier runs, 0 kept", as expected when the Vulkan backend returned no persistent identity. It is useful as a historical baseline only; no before/after gain is claimed. The driver VkPipelineCache already has its own persistent blob, keyed by the complete 32-byte Vulkan cache header (including pipelineCacheUUID), and an asynchronous reaper; do not implement a duplicate cache. The remaining new optimization is the kext's keyed reflection-answer store. The upstream merge and canonical patch exports are complete and pushed. Local series validation passes (46 reims-vgpu + 70 metal2vulkan patches), parser tests pass 21/21, and performance preflight run 50044110566 passed x64 build/host tests and ARM64 correctness. GPU patch run 50044093166 completed successfully: all 46 reims-vgpu patches and 70 metal2vulkan patches applied and compiled; the dedicated Vulkan pipeline-answer identity tests passed. Next: confirm that run, build a candidate with the new identity patch, and compare cold/warm device launches after obtaining explicit permission to install the candidate without replacing the user's existing iDroid installation.


R14: traced the cache architecture end-to-end to avoid duplicating work. DeviceOptions::pipeline_cache_dir is configured by the Vulkan backend to the user's cache directory; metal2vulkan-runtime persists the driver's vkGetPipelineCacheData blob under the complete 32-byte driver header, with an asynchronous reaper, four-blob retention and a 256 MiB per-cache bound. The translation store separately persists lowerings and render records under profile/semantics keys (default 128 MiB). The new Vulkan pipeline_answers_identity is a fourth layer: the kext's Metal reflection-answer table, previously memory-only for Vulkan. Android's Gpu.java explicitly sets HOME and XDG_CACHE_HOME to the app-private gpu directory, so the runtime's HOME/.cache store is available and stable across launches. Its v2 identity now binds device UUID, pipelineCacheUUID, vendor/device IDs, driver/API versions, translator profile fingerprint and translator semantics/artifact/runtime versions; PipelineAnswers::open also binds the host library build. A previous device log is available again, but it is from the old build and shows zero prior-run answers, so it cannot establish the new cache's effect. Do not claim performance improvement until the dedicated identity tests pass and matched cold/warm launches are measured.


R16: extended the portable GPU log parser with memory/residency and Shared-memory coherence reporting. It distinguishes the Private pool's sampled-at-take high-water, texture-block peak, Private blocks taken, runtime host-memory peak, live copied-buffer peak, cumulative Shared flush bytes, flush/invalidate call counts, average bytes per call, and (on builds that record them) time inside the Vulkan driver calls. The report explicitly warns that these scopes overlap or use different sampling windows and must not be summed or treated as process RSS. Added fixtures from the existing device capture and synthetic newer timing records; 21/21 parser tests and py_compile pass. Re-running the parser on the old capture reports 352 MiB Private-pool-at-take, 128 MiB texture blocks, 50 MiB Private blocks taken, 80 MiB host memory, 17.25 MiB live copies, 1,124.02 MiB across 1,651 flush calls (697.2 KiB/call), and 112.18 MiB across 8 invalidates. The old build did not record time inside those driver calls, so this is not evidence that flushing is a bottleneck. These are one workload's diagnostics, not a target budget or evidence of universal behavior.


R17: added an Android arm64 GPU runtime cross-build job to the manual Performance preflight. Its first run, 50046503092, succeeded: it applied the pinned GPU source series, installed the source-pinned Rust toolchain and aarch64-linux-android target, built reims-vgpu's Android shared library, compile helper and gpu-host with NDK 29 using committed metallibs, verified AArch64 ELF outputs, and uploaded the artifacts. That run used the v2 reflection-cache identity; the v3 loaded-library fingerprint patch passed cross-compilation; the v4 formatting-only patch requires a final rerun. This deliberately does not claim to build the iOS guest Metal bundle or a complete APK: build-gpu.sh bundle still requires the iOS SDK/Xcode, the repository's APK workflow expects an xcode-27 runner, and the repository currently has zero registered self-hosted runners. The macOS SDK probe queued for 15 minutes and was cancelled before any step ran; a retry is still queued without a runner. Do not install a candidate over the existing iDroid app without explicit approval.


R18: found and closed a subtle cache-safety gap specific to dynamically linked Android builds. PipelineAnswers::library_build previously fingerprinted current_exe() only; on Android that is libgpuhost.so, while the Vulkan implementation lives in the separately loaded libreims_vgpu.so. A library-only update could therefore leave the old reflection-answer build identity unchanged. Added a Unix dladdr lookup for the image containing the library code and included both host executable and loaded library file identities. Statically linked Unix hosts resolve both to the same file; Windows retains its executable identity path. Added tests for dladdr image resolution and the combined build fingerprint. The GPU patch workflow now checks formatting and runs both the loaded-image and pipeline-answer identity tests. The Android cross-build also verifies gpu-host dynamically depends on libreims_vgpu.so. This is a correctness guard for safe cross-run cache reuse, not a claimed speedup.


R19: identified a route to build a complete Android APK without an available Xcode runner. The upstream v0.10 release APK is pinned to tag commit e8f8d3c0f891f1e9f5610ba3733294df0a3aa63c, which matches the current upstream source baseline, and its APK SHA-256 is fe09ed677e39ade857a7fcdc4a50fac3e3dc64bb1caf2463c54512341d35998c. Added scripts/extract-upstream-apk-assets.py to extract only whitelisted guest bundles, audio, camera, daemons, installer payload and Vulkan driver libraries, preserving executable modes and verifying the wire-version-3 bundle. Added optional build_apk_candidate input to performance-preflight.yml; when enabled, the job downloads the newly built Android GPU runtime artifact, verifies the pinned release tag and APK hash, reuses those prebuilt guest assets, builds ikernel/fwprep and packages a debug-signed APK. It verifies alignment, signature, ARM64 ELF contents and gpu-host's dynamic dependency on libreims_vgpu.so. The candidate is not an update to the upstream-signed installation and has not been installed. The new job has not yet run.

R20: the first v3 GPU-patches workflow's repository-wide cargo fmt --check failed because several pre-existing upstream files are not rustfmt-clean; compilation itself succeeded. Removed the overly broad formatting gate, replaced it with rustfmt --check on only the three touched Rust files, and added a small formatting-only 48th reims-vgpu patch for the pipeline-answer identity signature. The next GPU-patches run must verify the targeted format check and the new loaded-image/cache tests.


R21: first optional APK-candidate attempt stopped at the upstream tag verification before downloading or extracting assets. The v0.10 tag is lightweight, so GitHub exposes refs/tags/v0.10 but no peeled refs/tags/v0.10^{} ref. Updated the candidate workflow to try the peeled ref first and fall back to the direct lightweight tag ref. The expected commit and APK SHA-256 were independently verified against upstream. No build or device state was changed by the failed attempt; rerun the candidate job after this fix.


R22: the v4 reims-vgpu job applied and compiled all 48 source patches, and the targeted rustfmt check passed. Its focused Rust tests then failed during SDL3's host test-harness build because ubuntu-24.04 lacked X11/Wayland development headers; this was an environment dependency, not a Rust assertion or Android cross-build failure. Added the SDL3 Linux video development packages to the reims-vgpu test job before running the identity tests. The next GPU-patches run must verify those tests complete.
