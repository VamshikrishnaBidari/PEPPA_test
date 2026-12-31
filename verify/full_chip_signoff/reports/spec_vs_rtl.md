# Specification vs. RTL Review — Stage S0 (`c4e9cda`)

Baseline specs: `docs/INTERFACE.md` (Phase 4.1 per-engine) + `phase5_dual_engine_and_area_report.pdf` (Phase 5 `0x0402` dual-engine / Split-Quad delta).

| Req ID | Domain | Spec Source | S0 Status | Summary |
| --- | --- | --- | --- | --- |
| REQ-ENG-001 | Engine/ISA | pio_asm(_v2/_v3).py | MATCH | All 9 opcodes, field boundaries (0/max/wrap), delay/side-set, jumps, stalls, wrap, PC=31 |
| REQ-ENG-002 | Engine/ISA | instr_mem_v4.v:47,53 | SPEC-SILENT | Reserved/illegal opcode encodings have defined non-hanging behavior (16'h07c0 no-op on fault) |
| REQ-ENG-003 | Engine/Shift | docs/INTERFACE.md 0x5D | MATCH | OSR (osr_v6, osr_field_v5) & ISR (isr_v5): LSB/MSB, counts 0/1/31/32, autopull/autopush, partial fills |
| REQ-ENG-004 | Engine/CRC | docs/INTERFACE.md 0x56..5B | MATCH | Programmable 32-bit CRC poly/XOR/residue/seed, bit order, zero-len, back-to-back, abort |
| REQ-ENG-005 | Engine/Div | docs/INTERFACE.md 0x5E..5F | MATCH | 16.16 fractional clk_divider: values 0/1/2/odd/even/max, live change, glitch-free tick |
| REQ-ENG-006 | Engine/Frame | docs/INTERFACE.md; P5 PDF 6.6 | MATCH | Fixed-frame (0x50..55) & variable descriptor (0x66..6B) lifecycle, snapshot retention, result hold |
| REQ-ENG-007 | Engine/PHY | P5 PDF 2.2 & Table 3 | SPEC-SILENT | PHY accel: stuffing, NRZI/Manchester, phy_config[15] RX resync, deglitch & dual-pin trap (0x70/71) |
| REQ-FIFO-001 | FIFO/SRAM | P5 PDF 2.5 | MATCH | p4_fifo_dual (USE_SRAM=1) hard-partitioned by mem_addr[8]: 128 TX & 64 RX DATA+META per engine |
| REQ-FIFO-002 | FIFO/Arb | P5 PDF 2.5 & 4.1 | MATCH | 3-tier 8-client SRAM arbiter (urgent alt, RX-write alt, 6-way RR 4-bit wrap): <=1 grant, no starvation |
| REQ-FIFO-003 | FIFO/Atomic | docs/INTERFACE.md; p4_fifo_dual.v | MATCH | Atomic RX mark/commit/rollback preserving published entries; TX/RX flush; capacity vs busy status |
| REQ-FIFO-004 | FIFO/ICG | P5 PDF 6.4 | SPEC-SILENT | 12x cg_cell on data buffers & split-clock rsecond0/1 ([31:0] gc_rd vs [38:32] clk) zero data/X loss |
| REQ-CSR-001 | CSR Map | P5 PDF Table 3 vs INTERFACE.md | MISMATCH | Full 0x00..7F map: per-eng 00..2F/40..4E/50..71; global 30..3F/4F=0402/72; unmapped 73..7F err=2 |
| REQ-CSR-002 | CSR Errors | INTERFACE.md vs top:499-510 | MISMATCH | Access gating (parked-only IMEM/CSR), RO/unmapped writes -> bus_err, 0x4D last_err, IRQ[14] (BUG-005) |
| REQ-CSR-003 | CSR Cmds | docs/INTERFACE.md; P5 PDF 2.2 | MATCH | 0x4E exact one-hot commands, 0x48 enable/atomic_rx, sticky 0x47[12] rx_stalled per engine |
| REQ-SPI-001 | Host SPI | P5 PDF 2.2 vs INTERFACE.md | MISMATCH | Mode 0 MSB-first 32b header (read/addr/mode/quad[21]/eng[20]/zero[19:16]/len), 8 dummy clks once |
| REQ-SPI-002 | Host SPI | P5 PDF 2.3 & 4.3 | SPEC-SILENT | Split-Quad data phase (ui[6:3]/uo[7:4]) up to 4 MHz SCLK; Modes 1-3/trunc CS/bad hdr characterized |
| REQ-PROTO-001 | Protocol/UART | ROADMAP_APPROVED.md | MATCH | UART TX/RX (baud, framing, parity, break, overrun) verified against independent Python model |
| REQ-PROTO-002 | Protocol/SPI | ROADMAP_APPROVED.md | MATCH | SPI engine master/slave (modes 0-3, bit order, CS framing) verified against independent Python model |
| REQ-PROTO-003 | Protocol/I2C | ROADMAP_APPROVED.md; P5 PDF 4.3 | MATCH | I2C (START/STOP/rep-START, ACK/NACK, clock stretch, 50ns deglitch, multi-byte) vs independent model |
| REQ-DUAL-001 | Dual-Engine | P5 PDF 2.5 & 4.3.1 | MATCH | Engine isolation: fault/recovery/restart/disable/flush in one engine never alters the other engine |
| REQ-DUAL-002 | Dual-Engine | P5 PDF Table 3 & 4.3.1 | MATCH | 0x72 GLOBAL_CTRL: sync_start, sync_stop, sync_irq_en cross-trigger, la_eng_sel, invalid bits err=2 |
| REQ-DUAL-003 | Dual-Engine | P5 PDF 4.3 | MATCH | Concurrent mixed protocols, private IMEM independence, shared SRAM contention, multi-M cycle soak |
| REQ-GPIO-001 | GPIO/Pins | P5 PDF 2.2 & Table 2 | MATCH | uio[3:0]=E0, uio[7:4]=E1, Finding A1 open-drain zero-glitch, preset_high, ena/rst_n/armed pad release |
| REQ-GPIO-002 | GPIO/Pins | tt_um_protocol_emulator.v:49-55 | SPEC-SILENT | uo_out gating (LA_TRIG/IRQ_ANY/IRQ1/MISO/QSPI_DO), async ~ui_in[0] & rst_n audit (BUG-006), ui[7] tie |
| REQ-IRQ-001 | Dual IRQ | INTERFACE.md; 5079866 Report | MATCH | Re-verify all 23 prior single-engine IRQ clauses (0x20..2F) on BOTH u_irq0 & u_irq1 (ENABLE_HOLDOFF=0) |
| REQ-IRQ-002 | Dual IRQ | irq_event_capture.v:90-108 | SPEC-SILENT | Modified irq_event_capture.v: ff_la_seen & la_fault_now deduplication without dropping distinct faults |
| REQ-IRQ-003 | Dual IRQ | irq_la_dual.v:92-181 | MATCH | New irq_la_dual.v: bus_eng decode, csr_wr_allow0/1 policy gating, independent u_irq0/u_irq1 CSR errors |
| REQ-IRQ-004 | Dual IRQ | P5 PDF Table 2; top:52-53,147 | MATCH | Dual IRQ pads (uo[1]=IRQ_ANY, uo[2]=IRQ1), simultaneous dual faults, sync_start vs rgrant0/1 tie |
| REQ-LA-001 | Shared LA | INTERFACE.md; 5079866 Report | MATCH | Re-verify all 10 prior LA clauses (0x30..3F, DEPTH=4, normal/aux, pulse acc, DONE freeze, 0x37 auto-inc) |
| REQ-LA-002 | Shared LA | la_top/trigger/capture diffs | SPEC-SILENT | Modified la_top/la_trigger/la_capture: cg_cell u_cg_vec/u_cg_m, comb hit, arm/sample_tick, ps_cnt[14:0] |
| REQ-LA-003 | Shared LA | irq_la_dual.v:118-166; top:54 | MATCH | 0x72[4] la_eng_sel switches observation taps, la_fault_trig, and la_event routing; uo[0]=LA_TRIG pad |
