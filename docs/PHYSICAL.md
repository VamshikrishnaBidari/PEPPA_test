# CMOS5L trial and physical risk

Use a **copy of the existing Phase 3.12 CMOS5L trial repo**, not an older SG13G2 project. The installer preserves the existing 25 ns clock, 8x4 tiles and workflow. It installs the official SRAM example's PDN extension/config subset, adapting the macro name to the 512x32 variant and instance to u_sram. The starting placement (3.36,3.78 FS) and stripe settings come from the smaller 256x16 example and are provisional for this larger macro. Check real LEF power columns and dimensions before hardening. The official example itself labels the SRAM power method experimental.

Source: https://github.com/TinyTapeout/ttihp-cmos5l-sram-example (check README, src/config.json, PDN plugin). The macro views must exist in the **pinned** flow PDK under libs.ref/sg13cmos5l_sram. No LEF/GDS/Liberty shipped here. Failure to resolve views is a blocker, not a reason to blackbox SRAM out of physical verification.

```sh
python3 install_trial.py /path/to/copy --sram-example /path/to/ttihp-cmos5l-sram-example
# or omit --sram-example to clone upstream on your own computer
# for actual IHP model in RTL and gate simulation, also pass:
# --sram-model-dir /path/to/ihp-sg13cmos5l/libs.ref/sg13cmos5l_sram/verilog
# alternate independent baseline (different copy of original pre-SRAM repo):
python3 install_trial.py /path/to/flops-copy --flops
```

Use a fresh original copy for each option. The default test/sram_model.v is a functional, one-cycle behavioral model (not a timing or electrical model). Do not synthesize it. If the 512x32 macro has different timing semantics, validate the FIFO controller with the official model before proceeding. The blackbox only declares logic I/O; power connections are specified through the PDN config.

Before commit/push inspect git diff, confirm the macro path/instance, placement/halo, and generated SDC clock. Run test/Makefile RTL and gate-level smoke tests. Existing Tiny Tapeout CI should run the GDS flow; inspect actual all-corner setup/hold, recovery/removal, max slew/cap/fanout, area, macro access delay, floorplan/routing congestion, power, LVS, DRC and precheck. Verify macro power stripes, VPWR/VGND connectivity, all three supply rails and IR-drop report. Example overrides disable certain intermediate Magic/PDN checks, so final KLayout precheck and LVS are mandatory. Do not regard successful synthesis or a generated GDS alone as signoff.

No real physical run was performed in this environment for Phase 4. Compare against Phase 3.12 only with identical clock and technology constraints. Generic gate counts in reports are not mapped area or timing.
