# Phase 4 SRAM-only Magic DRC exception

Apply this small overlay to the *existing* successful split-face PDN trial repo.
The verified vendor SRAM is RM_IHPSG13_1P_512x32_c2_bm_bist (instance u_sram).
No RTL, PDN topology, PDK, LEF or GDS changes.

```bash
unzip -o /path/to/phase4_sram_magic_guard.zip
git add src/config.json sram_magic_guard.py librelane_plugin_sram_magic_guard.py README_MAGIC_GUARD.md
git commit -m "Guard Magic DRC exception to validated SRAM interior"
git push
```

Rerun the GDS workflow from scratch. The registered new flow step
Project.CheckSRAMMagicDRC is inserted after Checker.MagicDRC. It reads the
actual final routed DEF in LibreLane's state and Magic's report and metric.
The stock Magic check is nonfatal; this new step remains fatal if any marker
touches or crosses the SRAM boundary, an unknown rule appears, or report
counts differ. It refuses missing positive-count reports and wrong macro
or unexpected orientation. Only the seven known rule categories from the
verified run qualify. A zero Magic count needs no waiver.
KLayout DRC remains enabled and fatal, and LVS, illegal overlap and final
IR-drop checks stay enabled.

Validation: all 115348 markers in the uploaded report were parsed and
strictly contained in the actual final DEF SRAM bounding box. Six
negative tests validated rejection (outside, boundary-touch, unknown
rule, count mismatch, malformed coordinate, missing count). Python
syntax checks pass. The LibreLane plugin API was checked against the
public documentation, but the new step has not been run in LibreLane in
this environment. Confirm the new step runs and reports PASS in the next
GitHub Actions log. If it is missing, do not accept the build.

Jane Street's FAQ explicitly permits nonfatal Magic markers confined to
the SRAM macro; official DRC and precheck remain required:
https://blog.janestreet.com/protocol-emulator-asic-competition/
