# Phase 4 — split-face SRAM PDN trial patch

Apply this archive to the **existing Phase 4 CMOS5L trial repository**, whose
failed run used the 512x32 1-port macro, 8x4 tile, 25 ns clock, and
Project.ExtendPowerStripes. This is a PDN-only overlay, not a replacement repository.
Create a Git branch or copy before overwriting the files.

## Apply and rerun

From the root of the existing trial repository:

```bash
git switch -c phase4-pdn-split-face
unzip -o /path/to/phase4_pdn_split_face_patch.zip
python3 tests/test_geometry.py
git add src/config.json src/pdn_cfg.tcl odb_stripes.py pdn_geometry.py librelane_plugin_sram_pdn.py check_pdn.tcl tests/test_geometry.py tests/geometry-results.txt README_PDN_FIX.md
git commit -m "Feed SRAM at separate supply faces without crossing macro obstructions"
git push -u origin HEAD
```

Run the existing GDS workflow on the new branch (fresh run; do not resume the
old run). No install_trial.py rerun, PDK modification, extra SRAM copy, RTL
change, LEF replacement, or clock relaxation is needed.

## What changed

- Moves only u_sram from (3.36, 3.78) FS to (3.36, 45.36) FS to make a lower
  PDN channel. The macro size and 10 um halo remain unchanged.
- Standard-cell PDN stays Metal4/Metal1. The Tcl explicitly rejects accidental
  global multilayer PDN (which would otherwise use the reserved TopMetal1).
- The post-PDN step keeps full-height original VPWR/VGND Metal4 trunks outside
  the SRAM footprint **and 10 um horizontal halo**, exposed as BPin shapes.
- Replaces crossing stripes with two physically separate internal Metal4 feeders
  per selected column. Each overlaps only 0.6 um into its same-net, exposed
  power-pin rectangle at the appropriate SRAM edge. No top-level stripe
  traverses the interior or the VDD!/VDDARRAY! gap.
- Two 2.4 um-wide internal Metal3 crossbars per supply per SRAM face, at safe
  inter-row Y coordinates, connect feeders to the nearest three external
  full-height same-net trunks. They use actual generated Via3 masters. The
  original Metal1 rails remain; their M1-to-M4 stacks are regenerated and
  every existing rail segment must have at least one landing.
- All macro views remain referenced directly from the original PDK. The
  original SRAM Verilog and FIFO controller are untouched. The only exported
  power port boxes are full-height M4 trunks, never internal stubs/crossbars.
  MAGIC_WRITE_LEF_PINONLY remains enabled.
- Enables real GDS KLayout DRC, Magic DRC and illegal-overlap checking. IR
  drop and LVS are explicitly enabled. ERROR_ON_PDN_VIOLATIONS remains 0
  because the initial pdngen check runs *before* the custom connectivity step;
  this is not a waiver of final power connectivity. If the final PSM fails,
  treat it as a blocking failure. Do not turn off the IR-drop report.

## Verification and scope

The new geometry was tested using the uploaded original SRAM LEF (104 power
pin shapes, 105 M4 obstruction rectangles) and actual original generated
stage-21 DEF trunk geometry, with modeled recut M1 rows for the shifted macro.
The tests cover both N/FS orientations, 12/20 selected VPWR and VGND columns,
all real M4 obstruction rectangles, missing pin/trunk, insufficient channel,
oversized via, signal overlap, and disconnected M1 row rejection. Eight tests
passed. All 105 obstruction rectangles have zero overlap with the planned
top-level M4 shapes. Standalone tests have one expected skip without the PDK
LEF. The previously uploaded GDS was separately checked: all 104 M4 pin
rectangles match the LEF. No PDK files are packaged in this patch.
To repeat vendor-specific checks:

```bash
python3 tests/test_geometry.py --lef /path/to/RM_IHPSG13_1P_512x32_c2_bm_bist.lef --def /path/to/original/stage21/tt_um_protocol_emulator.def
```

Python syntax and Tcl completeness checks passed. **OpenROAD/LibreLane and
KLayout are not installed in the assistant's workspace. The real OpenDB
adapter, the shifted floorplan, rail cut, DRC, IR drop, macro hookups,
STA, precheck and LVS have not been executed. This is a trial patch, not
a tapeout-qualified result.** In particular, the internal M3 strap width,
routing legality and IR-drop margin must be verified against the actual
routed design; exported power pins must match the final GDS.

## Early check (optional in local LibreLane environment)

Once Project.ExtendPowerStripes has written a new ODB, run:

```bash
PDN_ODB=/absolute/path/to/22-project-extendpowerstripes/tt_um_protocol_emulator.odb \
  openroad -exit check_pdn.tcl
```

This checks both VPWR and VGND in floorplanning mode; it ignores unplaced
cells. The full new workflow must still pass final PSM IR-drop report for both
supplies, detailed routing, KLayout/Magic DRC, LVS and Tiny Tapeout precheck.
Check the resulting tile LEF and GDS power ports, max slew/capacitance,
timing and IR-drop values. Do not accept a successful GDS artifact alone as
physical signoff. If the OpenDB preflight aborts, keep its error and send
the failed step log; it is designed to stop on unsupported geometry rather
than produce uncertain connections.

The earlier phase4_pdn_fix.py (local LEF editing approach) is NOT used.
