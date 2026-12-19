# Phase 4.10.3 — final targeted slew ECO trial

Requires the unchanged Phase 4.10.2 CMOS5L test repository. Do not install
over another phase or a different synthesis netlist. No RTL, config.json,
clock constraint, floorplan, PDN, SRAM views, PDK or DRC policy is modified.

## Change

The existing post-antenna selective NOR upsize pass now has seven targets
instead of five. The two added targets were directly verified against the
Phase 4.10.2 native DEF and slow-corner slew report:

| Driver | Output net | Old → new master | Prior violating pins |
|---|---|---|---:|
| _31871_/Y | _17481_ | sg13cmos5l_nor4_1 → sg13cmos5l_nor4_2 | 9 |
| _39173_/Y | _06896_ | sg13cmos5l_nor3_1 → sg13cmos5l_nor3_2 | 4 |

The original instance/master/net/pin-signature and connectivity guards
remain intact. Existing downstream placement, repair, antenna, timing,
routing and verification steps remain unchanged. The 4.10.2 audit is retained;
the new audit compares against 4.10.2 and explicitly verifies that the two
target drivers survive in the final DEF. If the flow legitimately changes
either driver or net identity, manually review the result rather than
bypassing the gate.

## Install and run

From the extracted package directory:

```sh
python3 install_phase4103.py ~/CrazyProjects/protocol_emulator_test --dry-run
python3 install_phase4103.py ~/CrazyProjects/protocol_emulator_test
cd ~/CrazyProjects/protocol_emulator_test
git diff --stat
git diff -- phase4102_odb_eco.py
git add phase4102_odb_eco.py audit_phase4103.py README_PHASE4103.md
git commit -m "Phase 4.10.3: target remaining slow-corner slew"
git push
```

Run a fresh full GDS workflow. After downloading the new GDS_logs artifact:

```sh
python3 audit_phase4103.py "/path/to/GDS_logs/runs/wokwi"
```

Acceptance: zero slew/cap/fanout violations at all three corners, zero
routing overflow, nonnegative timing slack, positive corrected and final
PDN evidence, unchanged macro-only Magic marker geometry, clean checked
DRC/LVS and retained ECO connectivity. Also verify TT precheck and gate-level
simulation independently. PPA/IR regressions are reviewed separately.

The change is tested offline against mocked OpenDB APIs and the actual
4.10.2 archive; a native 4.10.3 run is necessary to confirm electrical and
physical closure. There is no new waiver, changed timing limit or lowered
clock target.
