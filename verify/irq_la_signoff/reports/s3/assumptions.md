# S3 Formal Assumptions Review

Every formal wrapper in `verify/irq_la_signoff/formal/` enforces **only a single cycle-0 reset assumption** (`if (!f_past_valid) assume(!rst_n);`). No input protocol, timing, or fairness constraints are assumed.

| Wrapper | Assumptions | Impact / Vacuity Check |
|---|---|---|
| `fv_irq_watchdog.v` | `if (!f_past_valid) assume(!rst_n);` only (all data, control, grant, and subsequent reset inputs unconstrained) | Non-vacuous: all `irq_watchdog_cover` witness traces reached (`PASS`). |
| `fv_la_trigger.v` | `if (!f_past_valid) assume(!rst_n);` only (all data, control, grant, and subsequent reset inputs unconstrained) | Non-vacuous: all `la_trigger_cover` witness traces reached (`PASS`). |
| `fv_la_capture.v` | `if (!f_past_valid) assume(!rst_n);` only (all data, control, grant, and subsequent reset inputs unconstrained) | Non-vacuous: all `la_capture_cover` witness traces reached (`PASS`). |
| `fv_irq_event_capture.v` | `if (!f_past_valid) assume(!rst_n);` only (all data, control, grant, and subsequent reset inputs unconstrained) | Non-vacuous: all `irq_event_capture_cover` witness traces reached (`PASS`). |
| `fv_irq_recovery_fsm.v` | `if (!f_past_valid) assume(!rst_n);` only (all data, control, grant, and subsequent reset inputs unconstrained) | Non-vacuous: all `irq_recovery_fsm_cover` witness traces reached (`PASS`). |
