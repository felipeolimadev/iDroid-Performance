# iDroid Performance — Continue protocol

Current phase: R01 / P0, CI preflight dispatched after commit.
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
