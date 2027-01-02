/* Tiny Tapeout demo board v3 (RP2350B). Pin map and mux sequence follow TinyTapeout/tt-micropython-firmware. */
#include <string.h>
#include "pico/stdlib.h"
#include "hardware/clocks.h"
#include "hardware/dma.h"
#include "hardware/pio.h"
#include "hardware/pwm.h"
#include "hardware/spi.h"
#include "hardware/watchdog.h"
#include "proto.h"
#include "hal.h"

enum {
    P_CENA = 0, P_NCRST = 1, P_CINC = 2, P_NRST = 14, P_CLK = 16, P_CS = 17, P_SCK = 18, P_MOSI = 19,
    P_DI0 = 20, P_UI7 = 24, P_UIO0 = 25, P_DO0 = 37, P_IRQ = 34, P_IRQ1 = 35, P_MISO = 36
};
static uint cap_sm, cap_off, cap_dma;
#define DI_MASK (0xFull << P_DI0)                    /* ui[6:3]: quad write nibble */

/* in pins, 8 -- one sample per state machine cycle */
static const uint16_t cap_insn[] = { 0x4008 };
static const struct pio_program cap_prog = { .instructions = cap_insn, .length = 1, .origin = -1 };

static void out_pin(uint p, bool v) { gpio_init(p); gpio_put(p, v); gpio_set_dir(p, GPIO_OUT); }

static void board_init(void) {
    set_sys_clock_khz(160000, true);                 /* 160 / 4 = 40 MHz, 50 % duty */
    out_pin(P_NRST, 0); out_pin(P_CS, 1);
    out_pin(P_CENA, 0); out_pin(P_NCRST, 0); out_pin(P_CINC, 0);
    for (uint p = P_DI0; p <= P_UI7; p++) out_pin(p, 0);
    for (uint p = P_UIO0; p < P_UIO0 + 8; p++) { gpio_init(p); gpio_pull_up(p); }
    for (uint p = P_DO0; p < P_DO0 + 4; p++) gpio_init(p);          /* uo[7:4]: quad read nibble */
    gpio_init(P_IRQ); gpio_init(P_IRQ1);

    gpio_set_function(P_CLK, GPIO_FUNC_PWM);
    uint slice = pwm_gpio_to_slice_num(P_CLK);
    pwm_set_wrap(slice, 3);
    pwm_set_chan_level(slice, pwm_gpio_to_channel(P_CLK), 2);
    pwm_set_enabled(slice, true);

    spi_init(spi0, 2000000);                         /* clock is set first: baud derives from it */
    spi_set_format(spi0, 8, SPI_CPOL_0, SPI_CPHA_0, SPI_MSB_FIRST);
    gpio_set_function(P_SCK, GPIO_FUNC_SPI);
    gpio_set_function(P_MOSI, GPIO_FUNC_SPI);
    gpio_set_function(P_MISO, GPIO_FUNC_SPI);

    pio_set_gpio_base(pio0, 16);                     /* pins above 31 need the upper window */
    cap_sm = (uint)pio_claim_unused_sm(pio0, true);
    cap_off = (uint)pio_add_program(pio0, &cap_prog);
    cap_dma = (uint)dma_claim_unused_channel(true);
}

void hal_reset(void) {
    gpio_put(P_CS, 1); gpio_put(P_NRST, 0);
    for (uint p = P_UIO0; p < P_UIO0 + 8; p++) gpio_set_dir(p, GPIO_IN);
    gpio_put_masked64(DI_MASK, 0);
    sleep_us(5);
    gpio_put(P_NRST, 1);
    sleep_us(5);
}

void hal_select(uint16_t project) {
    gpio_put(P_NRST, 0);
    gpio_put(P_CINC, 0); gpio_put(P_NCRST, 0); gpio_put(P_CENA, 0);
    sleep_ms(10);
    gpio_put(P_NCRST, 1);
    sleep_ms(10);
    for (uint16_t i = 0; i < project; i++) {
        gpio_put(P_CINC, 1); sleep_ms(1);
        gpio_put(P_CINC, 0); sleep_ms(1);
        watchdog_update();
    }
    gpio_put(P_CENA, 1);
    hal_reset();
}

/* one SCLK period at 2 MHz (250 ns per half at 160 MHz); returns the lines sampled before the rising edge */
static inline uint64_t sclk_pulse(void) {
    busy_wait_at_least_cycles(40);
    uint64_t in = gpio_get_all64();
    gpio_put(P_SCK, 1);
    busy_wait_at_least_cycles(40);
    gpio_put(P_SCK, 0);
    return in;
}

/* header (and dummy byte on reads) on MOSI; data out on ui[6:3], data in on uo[7:4] */
static void quad_frame(const uint8_t *tx, uint8_t *rx, size_t ntx) {
    bool read = tx[0] & 0x80;
    size_t serial = read ? 5 : 4;
    gpio_put(P_SCK, 0); gpio_set_dir(P_SCK, GPIO_OUT); gpio_set_function(P_SCK, GPIO_FUNC_SIO);
    gpio_set_dir(P_MOSI, GPIO_OUT); gpio_set_function(P_MOSI, GPIO_FUNC_SIO);
    for (size_t i = 0; i < ntx; i++) {
        uint8_t q = 0;
        if (i < serial) {
            for (int b = 7; b >= 0; b--) { gpio_put(P_MOSI, tx[i] >> b & 1); sclk_pulse(); }
        } else {
            for (int shift = 4; shift >= 0; shift -= 4) {
                if (!read) gpio_put_masked64(DI_MASK, (uint64_t)(tx[i] >> shift & 0xF) << P_DI0);
                q = (uint8_t)(q << 4 | (sclk_pulse() >> P_DO0 & 0xF));
            }
        }
        rx[i] = q;
    }
    busy_wait_us_32(1);
    gpio_put_masked64(DI_MASK, 0);
    gpio_set_function(P_SCK, GPIO_FUNC_SPI);
    gpio_set_function(P_MOSI, GPIO_FUNC_SPI);
}

void hal_run(const uint8_t *tx, uint8_t *rx, size_t ntx, uint8_t *cap, size_t ncap, uint16_t div) {
    if (ncap) {
        pio_sm_config c = pio_get_default_sm_config();
        sm_config_set_wrap(&c, cap_off, cap_off);
        sm_config_set_in_pins(&c, P_UIO0);
        sm_config_set_in_shift(&c, false, true, 8);
        sm_config_set_fifo_join(&c, PIO_FIFO_JOIN_RX);
        uint32_t d = 4u * div;                       /* sample every `div` chip clocks */
        sm_config_set_clkdiv_int_frac(&c, (uint16_t)(d > 0xFFFF ? 0xFFFF : d), 0);
        pio_sm_init(pio0, cap_sm, cap_off, &c);
        dma_channel_config dc = dma_channel_get_default_config(cap_dma);
        channel_config_set_transfer_data_size(&dc, DMA_SIZE_8);
        channel_config_set_read_increment(&dc, false);
        channel_config_set_write_increment(&dc, true);
        channel_config_set_dreq(&dc, pio_get_dreq(pio0, cap_sm, false));
        dma_channel_configure(cap_dma, &dc, cap, &pio0->rxf[cap_sm], ncap, true);
        pio_sm_set_enabled(pio0, cap_sm, true);
    }
    if (ntx) {
        gpio_put(P_CS, 0); busy_wait_us_32(1);       /* chip needs >= 4 of its clocks */
        if (ntx >= 4 && (tx[1] & 0x20)) quad_frame(tx, rx, ntx);
        else spi_write_read_blocking(spi0, tx, rx, ntx);
        busy_wait_us_32(1); gpio_put(P_CS, 1); busy_wait_us_32(1);
    }
    if (ncap) {
        while (dma_channel_is_busy(cap_dma)) watchdog_update();
        pio_sm_set_enabled(pio0, cap_sm, false);
    }
}

uint16_t hal_pins(uint8_t mask, uint8_t value) {
    if (mask) {
        for (uint i = 0; i < 8; i++) {
            gpio_put(P_UIO0 + i, value >> i & 1);
            gpio_set_dir(P_UIO0 + i, mask >> i & 1);
        }
        busy_wait_us_32(2);
    }
    uint16_t v = 0;
    for (uint i = 0; i < 8; i++) v |= (uint16_t)(gpio_get(P_UIO0 + i) << i);
    return (uint16_t)(v | gpio_get(P_IRQ) << 8 | gpio_get(P_IRQ1) << 9);
}

static void usb_out(const uint8_t *p, size_t n) {
    while (n--) putchar_raw(*p++);
    stdio_flush();
}

int main(void) {
    board_init();
    stdio_init_all();
    watchdog_enable(4000, true);                     /* reboot if the firmware itself hangs */
    for (;;) {
        int ch = getchar_timeout_us(1000);
        if (ch != PICO_ERROR_TIMEOUT) proto_byte((uint8_t)ch, usb_out);
        watchdog_update();
    }
}
