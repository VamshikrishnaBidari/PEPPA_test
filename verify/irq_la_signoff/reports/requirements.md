## S0 Requirements Inventory

The source of truth for IRQ/LA behavior is [docs/INTERFACE.md](../docs/INTERFACE.md), not RTL comments. Its clauses are decomposed into 33 atomic requirements in [reports/spec_vs_rtl.md](../reports/spec_vs_rtl.md): `REQ-IRQ-001` through `REQ-IRQ-023` and `REQ-LA-001` through `REQ-LA-010`.

S0 static disposition: 27 `MATCH`, 6 `SPEC-SILENT`, and 0 confirmed `MISMATCH`. The traceability matrix records this static classification separately from behavioral evidence. Behavioral verification status is not assessed by S0.

The table below is a legacy RTL-comment inventory only. It is superseded for S0 by the 33 spec-derived requirements in `reports/spec_vs_rtl.md`; do not use it as the requirement baseline.

| Legacy ID | RTL-derived candidate (superseded) | Historical source |
|---|---|---|
| REQ-IRQ-001 | `csr_addr[4]=0` selects IRQ registers 0x20-0x2F; `csr_addr[4]=1` selects LA registers 0x30-0x3F. | `src/irq_interface.v` header |
| REQ-IRQ-002 | Selected CSR reads update the shared read data synchronously with one-cycle latency; `csr_ready` is asserted. | `src/irq_interface.v` header |
| REQ-IRQ-003 | A write to a read-only or undefined register raises the CSR error pulse. | `src/irq_interface.v` header |
| REQ-IRQ-004 | IRQ enable mask resets to zero and pending is raw status masked by enable. | `src/irq_regs.v` header |
| REQ-IRQ-005 | IRQ pending-clear writes clear native IRQ sources and the documented sticky-status bits; bit 11 also clears PHY error. | `src/irq_regs.v` header |
| REQ-IRQ-006 | Fault-cause status is sticky and write-one-to-clear. | `src/irq_regs.v` header |
| REQ-IRQ-007 | TX-low asserts at or below the programmed threshold and uses programmed hysteresis. | `src/irq_regs.v` header |
| REQ-IRQ-008 | RX-high is disabled at threshold zero; otherwise asserts at or above the programmed threshold and uses programmed hysteresis. | `src/irq_regs.v` header |
| REQ-IRQ-009 | Any write to IRQ_DROP_STALL clears its drop count. | `src/irq_regs.v` header |
| REQ-IRQ-010 | Retry configuration resets to 0xFF13; max retries zero prevents automatic restart. | `src/irq_regs.v`, `src/irq_recovery_fsm.v` headers |
| REQ-IRQ-011 | Recovery command valid remains asserted until grant; each wait, including grant wait, is timeout bounded. | `src/irq_recovery_fsm.v` header |
| REQ-IRQ-012 | Config fault with nonzero action does not retry and locks out. | `src/irq_recovery_fsm.v` header |
| REQ-IRQ-013 | Watchdog limit zero disables watchdog; a trip rearms on commit or when the engine stops running. | `src/irq_watchdog.v` header |
| REQ-IRQ-014 | Watchdog normalizes dependent stall flags before applying its ignore mask. | `src/irq_watchdog.v` header |
| REQ-LA-001 | LA sample vector bit assignments match the documented 32-bit vector layout. | `src/la_top.v` header |
| REQ-LA-002 | Auxiliary capture stores `{11'b0, pc, instr}` instead of the normal sample vector. | `src/la_top.v` header |
| REQ-LA-003 | LA depth is a power of two no greater than 32 and pointer width is log2(depth). | `src/la_top.v`, `src/la_capture.v` headers |
| REQ-LA-004 | LA captures a ring-buffer pre-trigger window followed by the configured post-trigger samples, then freezes. | `src/la_capture.v` header |
| REQ-LA-005 | Read index zero addresses the oldest stored sample. | `src/la_capture.v` header |
| REQ-LA-006 | Force/fault triggers arriving between sample ticks are retained until the next scheduled sample. | `src/la_capture.v`, `src/la_trigger.v` headers |
| REQ-LA-007 | A zero trigger mask never matches. | `src/la_trigger.v` header |
| REQ-LA-008 | Compare is against the selected 16-bit sample half, with optional rising-edge match mode. | `src/la_trigger.v`, `src/la_regs.v` headers |
| REQ-LA-009 | LA writes to read-only/reserved locations are flagged as errors; reserved reads return zero. | `src/la_regs.v` header |

These historical statements are not independent requirements or behavioral test evidence.