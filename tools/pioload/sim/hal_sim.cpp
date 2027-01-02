// Virtual demo board: the firmware protocol (proto.c) driving the Verilated RTL.
#include <cstdio>
#include <unistd.h>
#include "Vtt_um_protocol_emulator.h"
#include "verilated.h"
#include "hal.h"
#include "proto.h"

static Vtt_um_protocol_emulator *d;
static uint8_t ext_mask, ext_val;

static uint8_t pads() {                       // pull-ups when nobody drives
    uint8_t ext = (uint8_t)((ext_val & ext_mask) | ~ext_mask);
    return (uint8_t)((d->uio_out & d->uio_oe) | (ext & ~d->uio_oe));
}
static void clk() {
    d->uio_in = pads(); d->clk = 0; d->eval();
    d->uio_in = pads(); d->clk = 1; d->eval();
}
static size_t g_nc; static uint8_t *g_cap;
static unsigned long g_t; static unsigned g_div;
static void step() {
    clk();
    if (g_t % g_div == g_div - 1 && g_t / g_div < g_nc) g_cap[g_t / g_div] = pads();
    g_t++;
}
static void steps(int n) { while (n--) step(); }

extern "C" void hal_reset(void) {
    g_nc = 0; g_div = 1; g_t = 0;
    d->ena = 1; d->ui_in = 1; d->rst_n = 0; ext_mask = 0; steps(8);
    d->rst_n = 1; steps(8);
}
extern "C" void hal_select(uint16_t) { hal_reset(); }
extern "C" void hal_run(const uint8_t *tx, uint8_t *rx, size_t ntx, uint8_t *cap, size_t nc, uint16_t div) {
    g_cap = cap; g_nc = nc; g_div = div; g_t = 0;
    if (ntx) {
        d->ui_in = 0; steps(12);                              // CS setup
        bool quad = ntx >= 4 && (tx[1] & 0x20), read = tx[0] & 0x80;
        for (size_t i = 0; i < ntx; i++) {
            uint8_t q = 0;
            if (quad && i >= (read ? 5u : 4u)) {              // header (+dummy) done
                for (int shift = 4; shift >= 0; shift -= 4) {     // write on ui[6:3], read on uo[7:4]
                    uint8_t di = read ? 0 : (uint8_t)(((tx[i] >> shift) & 0x0F) << 3);
                    d->ui_in = di; steps(10);
                    q = (uint8_t)(q << 4 | (d->uo_out >> 4));
                    d->ui_in = di | 2; steps(10);
                }
                rx[i] = q;
                continue;
            }
            for (int b = 7; b >= 0; b--) {                    // SCLK = clk/20 = 2 MHz
                uint8_t m = (uint8_t)(((tx[i] >> b) & 1) << 2);
                d->ui_in = m; steps(10);
                q = (uint8_t)(q << 1 | ((d->uo_out >> 3) & 1));
                d->ui_in = m | 2; steps(10);
            }
            rx[i] = q;
        }
        d->ui_in = 0; steps(12); d->ui_in = 1; steps(12);     // CS hold, deselect
    }
    while (g_t / g_div < g_nc) step();
    g_nc = 0; g_div = 1; g_t = 0;
}
extern "C" uint16_t hal_pins(uint8_t mask, uint8_t val) {
    if (mask) { ext_mask = mask; ext_val = val; steps(16); }
    return (uint16_t)(pads() | ((d->uo_out >> 1) & 3) << 8);
}
static void out(const uint8_t *p, size_t n) {
    while (n) { ssize_t k = write(1, p, n); if (k <= 0) _exit(1); p += k; n -= (size_t)k; }
}
int main(int argc, char **argv) {
    Verilated::commandArgs(argc, argv);
    d = new Vtt_um_protocol_emulator;
    hal_reset();
    uint8_t buf[4096]; ssize_t n;
    while ((n = read(0, buf, sizeof buf)) > 0)
        for (ssize_t i = 0; i < n; i++) proto_byte(buf[i], out);
    return 0;
}
