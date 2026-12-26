## Spec vs RTL Summary

The independent interface source is [docs/INTERFACE.md](../docs/INTERFACE.md). The complete 33-row IRQ/LA requirement comparison, including RTL observations and per-row classifications, is maintained in [the S0 report](../verify/irq_la_signoff/reports/spec_vs_rtl.md).

S0 static review result: 27 `MATCH`, 6 `SPEC-SILENT`, and 0 confirmed `MISMATCH`. This is not behavioral verification. The six spec-silent details and implementation observations are listed in [the ambiguity register](../verify/irq_la_signoff/reports/ambiguities.md).

The RX watermark release equation is implemented as hysteresis around the documented assert threshold. The interface specifies threshold and hysteresis fields but not a more detailed release equation; source review found no confirmed discrepancy. A directed test is still needed to verify the implemented boundary behavior.

The initial no-waiver lint baseline failed only on `UNUSEDSIGNAL`. The current `make lint` run passes all ten tops with five signal/file-scoped waivers and no remaining warnings; no broad `-Wno-*` option is used. See [the waiver justifications](../verify/irq_la_signoff/reports/waivers.md), [the current lint log](../verify/irq_la_signoff/reports/s1/lint.log), and the native Yosys logs under `../verify/irq_la_signoff/reports/s1/yosys/`.

## Source availability

The independent `docs/INTERFACE.md` is present and is the source used for the IRQ/LA comparison in `verify/irq_la_signoff/reports/spec_vs_rtl.md`. RTL headers are used only to navigate implementation details, not as substitutes for the specification.

## Findings and unresolved observations

| ID | Area | Observation | Classification |
|---|---|---|---|
| RTL-OBS-001 | RX watermark hysteresis | RX asserts at the documented threshold and deasserts below the threshold by the programmed hysteresis amount. The interface specifies threshold and hysteresis fields but not a more detailed release equation. | Static review found no confirmed mismatch; a directed test is still needed to check boundary behavior. |
| RTL-OBS-002 | Register write semantics | IRQ W1C and clear-on-write side effects follow the register map; reserved LA reads return zero and writes are errors. | Static review agrees with the stated interface behavior. |
| RTL-OBS-003 | LA parameter constraints | Comments require power-of-two depth <=32 and `PTR_W=log2(DEPTH)`, but no parameter assertion/check is present in the inspected modules. Current chip instance is depth 4/pointer 2 and satisfies the comment. | Constraint enforcement not established; not a discrepancy without a spec requirement. |
| LINT-OBS-001 | IRQ/LA lint baseline | The pre-waiver Verilator `--lint-only -Wall` run reported only `UNUSEDSIGNAL` on upper GPIO bits, unconsumed threshold/retry slices, and `clr_pending` slices. | Five scoped justifications are in `verify/irq_la_signoff/reports/waivers.md`; the current per-top run passes without other warnings. |

No confirmed doc-vs-RTL discrepancies were found in the reviewed IRQ/LA clauses. Recovery FSM encodings 13-15 are unnamed invalid encodings and transition to IDLE by the default case. This static comparison does not establish runtime correctness; broader project validation summaries are in `docs/VALIDATION.md`.

## Tool Availability

The signoff preflight captured Verilator, Yosys, SymbiYosys, Icarus Verilog, and solver tools as available. Tool presence does not imply that simulation, formal, or mutation stages ran; those focused targets remain stubs.

## Verification Boundary

This report is an S0 static spec-to-RTL review. It does not prove formal properties or measure mutation coverage. The focused S2 target now runs a small directed IRQ/LA suite; its partial requirement coverage is in `verify/irq_la_signoff/reports/s2/coverage.md`. The focused `formal` and `mutate` targets remain unimplemented.