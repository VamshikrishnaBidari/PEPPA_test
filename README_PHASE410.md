# Phase 4.10 — controlled CMOS5L physical-design optimization trial

**Starting point:** successful Phase 4 run at commit
`465288418480c4ebe900fc64b189c576f622968d`, 8x4 SG13CMOS5L tile,
40 MHz (25 ns), one 512x32 single-port SRAM. This is an overlay for that
existing trial repository, not a replacement, and not a proven new GDS.

## Apply once, from the existing successful trial repository

Download and extract the ZIP to a temporary directory outside the repo.
For example (change the download location if necessary):

```bash
cd /path/to/protocol_emulator_test
git switch -c phase4-10-opt
unzip ~/Downloads/phase4_10_cmos5l_optimization_trial.zip -d /tmp/phase410
python3 /tmp/phase410/install_phase410.py . --dry-run
python3 /tmp/phase410/install_phase410.py .
git diff -- src/config.json
git status --short
git add src/config.json librelane_plugin_phase410_pdn_checks.py phase410_check_pdn.tcl audit_phase410.py README_PHASE410.md
git commit -m "Phase 4.10: optimize placement and routed electrical repair with mandatory PDN checks"
git push -u origin HEAD
```

Run the existing GDS Actions workflow on **this branch, from scratch**.
Do not rerun the Phase 4 installer, resume a previously failed run, or
replace the original PDN extension and Magic guard plugins. Do not manually
edit generated `src/config_merged.json`; the Tiny Tapeout tooling regenerates it.

The installer verifies the selected 30 synthesized Verilog inputs, original
PDN and Magic guard scripts, macro setup, info.yaml source list, clock and
tile against the archived successful run. It refuses an unrecognized config,
modified baseline files, and conflicting new files. The internal hash
manifest stays in the extracted ZIP; it does not need to be committed.
A fresh branch is your rollback point. Only the five files listed in git add
are added/changed. The old RTL, PDK files, SRAM GDS/LEF, tests, existing
workflow and pin assignments are not modified.

## Changes from the actual resolved baseline

| Setting | Old | Balanced candidate | Reason |
|---|---:|---:|---|
| PL_TARGET_DENSITY_PCT | 60 | 55 | Spread local hotspots; check wire length and delay too |
| PL_TIMING_DRIVEN | false | true | Timing-aware placement |
| PL_ROUTABILITY_DRIVEN | true | true | Preserve routability-driven optimization |
| GRT_ADJUSTMENT | 0.30 | 0.25 | Router-recommended capacity-model adjustment |
| GRT_OVERFLOW_ITERS | 50 | 100 | Additional opportunities to clear overflow |
| GRT_ALLOW_CONGESTION | true | false | Require actual global-router success |
| MAX_FANOUT_CONSTRAINT | 10 | 8 | Match the observed library max fanout of 8 |
| CTS_OBSTRUCTION_AWARE | default | true | Avoid buffers on macro/blockages during CTS |
| RUN_POST_GRT_DESIGN_REPAIR | false | true | Repair electrical violations using routed estimates |
| RUN_POST_GRT_RESIZER_TIMING | false | true | Additional setup/hold refinement |
| GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH | 0 | 750 um | Repair excessively long wires, not a guarantee on final total net length |
| GRT_DESIGN_REPAIR_MAX_SLEW_PCT | 10 | 15 | Repair margin, not a relaxed library limit |
| GRT_DESIGN_REPAIR_MAX_CAP_PCT | 10 | 20 | Repair margin, particularly for SRAM load |
| PL/GRT hold margins | 0.10/0.05 ns | unchanged | Never create apparent closure by weakening timing |

Baseline evidence for the wire-length knob: net901, net1417 and net1145
were 1856.03, 1818.995 and 1655.395 um total routed wire length respectively,
and their drivers were among the final capacitance/fanout violations.
293 routed nets exceeded 750 um total length. The resizer's wire-length
cap is not the same measure as total branched net length; 750 um is an
engineering starting point. Judge benefit from the actual new repair
logs and extracted metrics, not from config alone.

CTS keeps the prior auto cluster sizing, clock buffer library and half NDR.
Shrinking leaf clusters alone does not directly repair the four internal
16-load branches (limit 8) and may add clock buffers. Physical experiments
can still increase buffer count and power; check the final trade-offs.
The root fanout setting and post-GRT repair may fix data branches but are
not guaranteed to fix internal CTS branches. Do not arbitrarily insert
clock gates or change reset functionality.

Two optional **diagnostic** trials, not additional required runs:

```bash
# If the experimental post-GRT timing stage aborts/hangs:
python3 /tmp/phase410/install_phase410.py . --profile repair-only
# If post-GRT design repair itself aborts/hangs, isolate placement/CTS:
python3 /tmp/phase410/install_phase410.py . --profile placement-only
# If the 55% experiment still has strict global-routing overflow, try 50%.
python3 /tmp/phase410/install_phase410.py . --density 50
```

The profile options leave the other settings unchanged; repair-only only
switches post-GRT timing optimization off; placement-only disables both
experimental post-GRT stages. Use a separate Git branch/commit for each
comparison. The default is balanced at density 55. No profile allows
congestion, changes the clock, or disables the new safety gates. Do not run
all profiles unless necessary. LibreLane documents both post-GRT stages as
experimental; a hang or failure is not evidence that the design is fixed.

## Mandatory PDN checks

Original incomplete pdngen -> original `Project.ExtendPowerStripes` ->
**Project.CheckCorrectedPDN** -> remaining PnR -> original IRDropReport ->
**Project.CheckFinalPDN**.

- The first check calls OpenROAD `check_power_grid -net VPWR/VGND -floorplanning`
  on the exact post-extension ODB (before RemovePDNObstructions). It checks
  the connected grid and fixed macro while ignoring nonfixed cells.
- The second uses the final routed ODB, checks both nets without
  `-floorplanning`, and requires both nominal IR-drop metrics.
- Each check requires a successful process exit, a positive Tcl return,
  the explicit PSM-0040 connectivity report for each net, and no PSM
  warnings/errors. Missing, malformed or failed evidence stops the flow.
- The 13,599 historical preliminary violations remain visible; they are not
  erased or reclassified as final errors. ERROR_ON_PDN_VIOLATIONS is kept
  nonfatal **only for that original pre-extension checker**. New independently
  named floorplan/final metrics record the actual checks.
- Existing original Magic SRAM-only guard, KLayout DRC, LVS, overlap,
  antenna checks and precheck/GLS remain in place. The Magic exception
  is valid only if the original guard reports zero outside-macro errors.
  No new waiver; KLayout XOR stays at its existing disabled setting.

If one of the new PDN checks fails, send the log from that step; do not turn
it off. This is deliberately fail-closed. The 0.10% baseline IR estimate
was nominal with no realistic external source location file. This trial
does not claim worst-case voltage integrity or EM closure.

## After the Actions run

The two new logs must show PASS, and the existing SRAM guard must still pass.
If completed, extract the GDS_logs artifact and run:

```bash
python3 audit_phase410.py /path/to/GDS_logs/runs/wokwi
```

Or locally, `python3 audit_phase410.py runs/wokwi`. If released as an artifact
with a different extraction structure, pass the directory containing
`resolved.json`, `final/metrics.json` and numbered steps. It reports per-corner
slew/cap/fanout and timing, all reported global-route overflow, explicit PDN
gate metrics/logs, DRC/LVS/antenna, area/power/Fmax/hold buffers and wire length.
Exit 0 = local hard targets satisfied; exit 1 = target violations remain;
exit 2 = missing evidence/incomplete run. PPA regressions and low positive
hold margin are called out as follow-ups, not hidden by a passing flow.
It does not replace TT precheck or gate-level/RTL regression.

Comparison criteria before Phase 5:

- Zero global-route overflow and final detailed-route DRC.
- Both corrected and final power-grid connectivity checks pass; retain final
  IR-drop estimates, compare to 1.157 mV VPWR and 1.135 mV VGND baseline.
- Zero max slew/cap/fanout violations across all three corners, zero
  setup/hold violations, KLayout DRC/LVS/antenna/critical disconnects zero,
  Magic outside-macro violations zero.
- Compare slow-corner Fmax estimate (45.28 MHz), minimum hold slack
  (10.75 ps; prefer >= 50 ps without violating setup), 2,675 hold cells,
  0.379 mm2 standard-cell area, 8.795 mW estimated nominal power. Do not
  trade a functional or electrical failure for a smaller area or faster estimate.
- Run the original RTL tests and gate-level test; confirm all TT prechecks.

If any electrical problems remain, investigate the final net/driver/sink
list and placement before a targeted SRAM output buffer/receiving-register,
reset distribution, or IMEM/CSR pipeline change. That is a separate RTL
trial and must preserve SPI latency, reset sequencing and FIFO semantics.
Do not assume the 10 SRAM output cap violations are solved by changing
the resizer; measure.

### What was and was not tested here

The installer and audit were exercised on archived Phase 4 files; guard
logic and Tcl command sequencing were tested with positive and negative
fixtures. No RTL changes, no external PDK changes and no synthesized netlist
changes are shipped. OpenROAD, LibreLane and the CMOS5L PDK are not installed
in the assistant's environment, so the real PSM guard commands, placement,
CTS, routing and STA must be tested in your existing workflow. These
candidate parameters have no measured PPA improvement yet.

Reference documentation:
- LibreLane variables: https://librelane.readthedocs.io/en/latest/reference/step_config_vars.html
- LibreLane flows: https://librelane.readthedocs.io/en/latest/reference/flows.html
- OpenROAD PDNSim: https://openroad.readthedocs.io/en/latest/main/openroad/psm/README.html
- OpenROAD CTS: https://openroad.readthedocs.io/en/latest/main/openroad/cts/README.html
