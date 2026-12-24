# IRQ/LA Spec Ambiguities

The rows below identify behavior not fixed by `docs/INTERFACE.md`. No reading is selected as normative, and no tests were run for these ambiguities in this task.

| Topic | Plausible readings to test | Current RTL behavior | Status |
|---|---|---|---|
| Watchdog overlap normalization | Only the documented dependency classes are suppressed; or each named bit dependency is suppressed exactly as in the RTL. The spec gives no bit equations. | Bit 6 is suppressed under 7; bits 5:4 are suppressed under 7:6 before applying ignore mask. | NOT VERIFIED; clarify exact bit mapping. |
| Command grant on timeout edge | A grant on the boundary completes the command; or timeout wins at the same sampled edge. | Grant wins. | NOT VERIFIED; spec gives no tie-break. |
| Action decode and latch | Event-time action is fixed for the event; or policy is evaluated later. The spec only rejects policy writes while busy. | Event-time action is latched; production top rejects policy writes while busy. | NOT VERIFIED; implementation mechanism is not normative. |
| Recovery busy / 0x2B status | Busy may cover only FSM states, or also capture/event/decision pending; 0x2B exact bit assignments are unspecified. | Busy includes capture/event/decision/FSM activity; status busy is bit 1. | NOT VERIFIED; request authoritative status definition. |
| Shared prescaler | Prescaler could run only during active FSM busy, or while busy and holdoff is nonzero. | It runs while busy or hold count is nonzero; current production build disables holdoff. | NOT VERIFIED; exact enable equation is unspecified. |
| Step timeout counting | Timeout may count all recovery states, or only command/engine wait states. | Step counter advances only in the enumerated wait states. | NOT VERIFIED; state set is unspecified. |
| Release with pending decision | Release may be ignored for every pending event, or only when a nonzero recovery policy is pending. | It is allowed when all pending policies resolve to action zero. | NOT VERIFIED; interaction is unspecified. |
| LA build/compare details | Build-info bit encoding, zero-mask behavior, and exact edge-mode history timing have multiple plausible readings. | Build-info is fixed; zero mask never matches; edge history updates at sample ticks. | NOT VERIFIED; details absent from spec. |
