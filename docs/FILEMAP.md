# File map (GDS list = info.yaml source_files)

## Hierarchy
tt_um_protocol_emulator.v        top: register map, error codes, pad gating
- host_spi_ctrl_v2.v             SPI / quad SPI pins -> register bus
- p4_fifo_dual.v                 TX/RX FIFOs of both engines on one SRAM
- cg_cell.v                      clock gating cell
- sram_bb.v                      empty shell of the SRAM macro (sim uses test/sram_model.v)
- sequencer_phase3_12.v (x2)     one protocol engine
  - instr_mem_v4.v               32-word program memory
  - isa_extension_v4.v           two-word / stream instruction adapter
  - decoder_v4.v                 instruction decode
  - pc_control_v3.v              program counter, delays, repeat, wrap
  - clk_divider.v                fractional bit-rate tick
  - scratch_xy.v                 X, Y and MODE registers
  - osr_v6.v, osr_field_v5.v     output shift register
  - isr_v5.v                     input shift register
  - gpio_pad_mux_v4.v            pin direction, open drain, input synchronizers
  - phy_accel.v                  bit stuffing and line coding
  - crc_engine.v                 programmable CRC
  - frame_config_v4.v            frame/PHY configuration registers
  - frame_lifecycle_v5.v         frame start, abort, result
  - frame_stream_v5.v            bit index, CRC/stuff/append windows
- irq_la_dual.v                  two IRQ controllers + one logic analyzer
  - irq_controller.v (x2): irq_regs.v, irq_event_capture.v, irq_watchdog.v, irq_recovery_fsm.v
  - la_top.v: la_regs.v, la_trigger.v, la_capture.v

## In extra/rtl/, not in the GDS flow
- Older versions: frame_config_v3, frame_lifecycle_v4, frame_stream_v4, isr_v4,
  osr_field_v4, osr_v4, osr_v5, sequencer_phase3_10, sequencer_phase3_11
- Old trial tops: tt_um_phase310_trial, 311, 312
- Replaced: p4_fifo (by p4_fifo_dual), irq_interface (by irq_la_dual)
- Template leftover: project.v

## Other folders
- test/                    TinyTapeout SPI smoke test, PDN geometry test
- test/irq_la/   IRQ/LA formal, mutation and sim (top/ uses the old file list)
- test/system/           these system tests
- docs/                    INTERFACE.md describes build 0x0401; the RTL reports 0x0402
- *.py and *.tcl in root, src/pdn_cfg.tcl, src/config.json   physical flow
