# Protocol emulator Phase 4

Single programmable engine with 32 writable 16-bit instructions, four bidirectional protocol pins, SPI host port, TX/RX FIFO, interrupt and four-sample analyzer. Initial build target 40 MHz. Default host maximum 2 MHz in Mode 0. Use fixed-address FIFO bursts rather than a separate transfer per half-word. See Phase 4 archive docs for the register map and examples.

## External pins
- ui[0] host CS_N; ui[1] SCLK; ui[2] MOSI; uo[3] MISO; uo[1] active-high IRQ
- uio[0:3] protocol GPIO; upper four reserved
- standard clk, rst_n and ena. Deselect resets engine, reload after selection.
- I2C/CAN-style open drain: set board-level open-drain mask in CSR 0x4A[7:4], use appropriate external pull-ups and transceivers. One pin per signal, not per protocol. All outputs are released while disabled.
