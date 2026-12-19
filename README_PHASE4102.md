# Phase 4.10.2 — electrical closure trial (CMOS5L)

**Keep the working Phase 4.10 commit.** This is a targeted physical ECO
candidate, not a demonstrated clean post-route result. The reference run had
zero global routing overflow, two positive PDN checks, zero KLayout and LVS
errors, and positive timing slack at 25 ns, but nonzero electrical violations.

## What changes

| Stage | Change |
|---|---|
| After global placement, before native GPL repair | Isolate the 32 used SRAM DOUT pins with existing sg13cmos5l_buf_2 cells. Seeds come from actual oriented Metal2 pin geometry on the north face, 16 µm above the macro edge. Native placement legalizes them; the new cells alone are protected from removal. No flop or FIFO latency. 32 rather than 7 avoids chasing which bits exceed 64 fF after reroute. |
| After CTS, before timing repair | Clone only noninverting CTS branch drivers with too many downstream clock buffers and sufficient upstream fanout headroom. Spatially balance groups, keep same clock depth and master, legalize with native DetailedPlacement. The archived tree requires four clones (parent 4 → 8 loads, each original 16 → 8). Changed/unsupported topology is logged, never silently forced. |
| After first antenna repair | Verify the five archived NOR driver/net/master identities and pin lists; upsize matching _1 instances to _2. Split small antenna-loaded signal nets with ≥8 loads and the identified late-diode risks at ≥8, including the actual diode terminals when moved. Each split leaves ≤8 loads per driver. Do not remove diodes. |
| Native post-GRT design/timing repair | Repeat the built-in design repair after our ECO; preserve 750 µm wire repair limit, use 25%/25% slew/cap guard margins instead of 15%/20%. These are repair margins, not looser signoff limits. Native placement/rerouting and setup/hold repair handle the ECO changes. |
| After post-GRT timing repair | Run the native antenna repair once more, then standard DRT, antenna checking, extraction, all-corner STA, PDN, Magic, KLayout and LVS. Final DRT can still change loads; the final audit must pass. |
| Audit | Actual final hold instances + cross-checked delay-master count, post-ECO evidence and step order, normalized Magic geometry fingerprint, all previously enforced timing/DRC/PDN checks. |

The original 30 RTL source files, SRAM type/placement/orientation, existing PDN
Tcl and DRC guard, 8x4 tiles, 40 MHz clock, MAX_FANOUT_CONSTRAINT=8,
clock uncertainty/derates, hold margins, legal routing layers and PDK files are
unchanged. No timing exceptions are added. No modified LEF/GDS/Liberty.
No larger memory, new accelerator, or IMEM/CSR pipeline stage.

The CTS clone is intentionally lower area than adding two series buffers to each
overloaded branch: same depth, four new buffers in the reference topology.
Clock skew, load and hold must be remeasured. No attempt to force lower hold
buffer counts by changing hold margins. IMEM-to-CSR changes are deferred until
the physically corrected timing path is known.

## Install

Unzip the trial next to your existing repo (not into src/). From the unpacked
directory, execute:

```bash
python3 install_phase4102.py /path/to/protocol_emulator_test --dry-run
python3 install_phase4102.py /path/to/protocol_emulator_test
cd /path/to/protocol_emulator_test
git status --short
git diff -- src/config.json
git add src/config.json librelane_plugin_phase410_pdn_checks.py phase410_check_pdn.tcl \
  librelane_plugin_phase4102.py phase4102_odb_eco.py phase4102_policy.py \
  audit_phase4102.py README_PHASE4102.md
git commit -m "Phase 4.10.2: targeted CMOS5L electrical closure trial"
git push
```

Run the fresh GDS workflow (do not resume an old run). Use a separate trial
branch if the workflow is configured to run that branch. Installer accepts the
verified Phase 4 baseline, exact balanced 55% Phase 4.10 config, or its exact
Phase 4.10.2 config. It checks original RTL, PDN and Magic guard hashes and source
list, and refuses unrelated config edits or overwritten project scripts.
Do not replace the whole repo, PDK, or SRAM files.

## After the GDS run

Download GDS_logs, precheck_reports, gatelevel_test_results, tt_submission.
Extract GDS_logs and use:

```bash
python3 audit_phase4102.py /path/to/GDS_logs/runs/wokwi
```

PASS requires 0 final slew/cap/fanout at each of 3 STA corners, 0 setup/hold
violations, positive report margins, zero overflow/error targets,
positive corrected and final PDN checks, all 32 output buffers retained and
directly connected, correct ECO order and positive completion markers,
and matching normalized Magic marker geometry. The normalization handles
vertical fragmentation observed between the two earlier runs; a changed
fragmentation/geometry must be reviewed, not blindly waived.
Separate TT precheck and gate-level tests must pass. PPA/IR results are compared
to Phase 4.10 (44.942 MHz estimated Fmax, 2996 hold-named delay cells, 5211
timing-repair buffers, 0.361434 mm² stdcell area, 8.4205 mW vectorless power).
These are not measured silicon values.

If the flow fails: give first failing stage's full log, plus flow.log,
warning.log, error.log, resolved.json and that stage's state_in/out.json if
available. For actual signoff failures send the same merged tar.xz as before.
Do not switch off any new check.

## Validation status

Offline Python unit tests exercise mocked OpenDB connectivity and placement seeds,
random partitions, bounded headroom, clock clone balance, antenna/slew effects,
installer protections and final audit parsing. Archive-based checks confirm
reference connectivity and exact baseline counts/geometry. Native steps use the
same LibreLane plugin interface as the verified PDN extension. All original tool/PDK version metadata is checked by the audit. The exact pinned
OpenROAD/LibreLane 3.1.0rc1 runtime and CMOS5L PDK are unavailable locally.
Native ODB execution, legal placement, post-route STA, power and physical
verification are therefore **pending the fresh GitHub Actions run**. See tests
for reproducible offline evidence; these are not routed candidate metrics.
