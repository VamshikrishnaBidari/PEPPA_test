# Verilator Waivers

Five scoped waivers suppress only the baseline `UNUSEDSIGNAL` diagnostics. They do not change RTL, synthesis inputs, or the netlist. No other warning class is waived.

| # | File/signal match | Reason |
|---|---|---|
| 1 | `irq_interface.v`, `gpio_*` | The analyzer consumes GPIO[3:0]. The production top ties `gpio_in[7:4]` low and drives `uio_out[7:4]` and `uio_oe[7:4]` low. |
| 2 | `irq_controller.v`, `tx_thr` | Threshold bits [11:9] are not consumed by control logic. The interface specifies a 9-bit count and hysteresis [15:12], but does not explicitly call the remaining bits reserved. The 16-bit register retains writes for readback. |
| 3 | `irq_controller.v`, `rx_thr` | Same field/readback behavior as `tx_thr`; threshold bits [11:9] are not consumed by control logic. |
| 4 | `irq_controller.v`, `retry_cfg` | RTL consumes [4:0] and [15:8]. Bits [7:5] are not consumed and are retained for readback. The interface map does not explicitly label these bits reserved. |
| 5 | `irq_event_capture.v`, `clr_pending` | This module uses sticky clear bits [9:11,14:15]. Watermarks [13:12] are live levels, result-valid uses a separate ACK, and [7:0] clears external IRQ sources. |

The waiver file is `verify/irq_la_signoff/lint.vlt`. `make lint` passes it before the RTL source list and still runs `--lint-only -Wall` for each top independently. Any diagnostics not matched by these five rules remain visible and fail the target.