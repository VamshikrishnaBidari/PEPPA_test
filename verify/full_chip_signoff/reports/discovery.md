# Stage S0 Repo Discovery & Scope Freeze (`c4e9cda`)

- **Branch / Commit:** `Prahlad_test` @ `c4e9cda165011749ff1056890fbe321b909d4653`
- **Target:** `tt_um_protocol_emulator`, Tiny Tapeout IHP SG13CMOS5L 130 nm, 8x4 tiles, 25 ns (40 MHz), `DEVICE_ID_VERSION = 0x0402`
- **Active FIFO / Memory:** `p4_fifo_dual #(.USE_SRAM(1))` backed by 1x `RM_IHPSG13_1P_512x32_c2_bm_bist` (`u_sram`, hard-split on `mem_addr[8]`: 128 TX / 64 RX per engine); 2x private 32x16 flop `instr_mem_v4` (no latch RAMs, no shared-IMEM program-offset fetch).
- **Frozen RTL Scope:** 31 files in `info.yaml` / `test/Makefile` `PROJECT_SOURCES`. 15 obsolete/single-engine `.v` files in `src/` excluded from build.
- **Prior `5079866` IRQ/LA Sign-Off Invalidation Verdict:**
  - Replaced (INVALIDATED): `irq_interface.v` -> `irq_la_dual.v`
  - Logic/port/ICG modified (INVALIDATED): `irq_event_capture.v`, `la_top.v`, `la_trigger.v`, `la_capture.v`
  - Formatting/comment diff (INVALIDATED by file-change rule; LEC + re-run): `irq_regs.v`, `la_regs.v`
  - Byte-identical (standalone S1/S3 valid; dual-engine S2/S4 integration REQUIRED): `irq_controller.v`, `irq_recovery_fsm.v`, `irq_watchdog.v`
- **Tool-verified hierarchy & instance counts:** Logged in `reports/preflight.log` and checked automatically by `s0_validate.py`.
