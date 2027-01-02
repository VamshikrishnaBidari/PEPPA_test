/* Framing: COBS(payload | crc16) 0x00.  Request: cmd seq body.  Reply: cmd|0x80 seq status body. */
#include <string.h>
#include "proto.h"
#include "hal.h"

#define MAX_TX   2048
#define MAX_CAP  8192
#define MAX_REQ  (2 + 6 + MAX_TX + 2)
#define MAX_REP  (3 + MAX_TX + 1 + MAX_CAP + 2)

static uint8_t in[MAX_REQ + MAX_REQ / 254 + 2], req[MAX_REQ], rep[MAX_REP];
static uint8_t enc[MAX_REP + MAX_REP / 254 + 2];
static size_t n_in;
static int overflow;

static uint16_t crc16(const uint8_t *p, size_t n) {
    uint16_t c = 0xFFFF;
    while (n--) {
        c ^= (uint16_t)(*p++ << 8);
        for (int i = 0; i < 8; i++) c = (c & 0x8000) ? (uint16_t)(c << 1 ^ 0x1021) : (uint16_t)(c << 1);
    }
    return c;
}

static size_t cobs_decode(const uint8_t *s, size_t n, uint8_t *d, size_t max) {
    size_t i = 0, o = 0;
    while (i < n) {
        uint8_t code = s[i++];
        for (uint8_t k = 1; k < code; k++) {
            if (i >= n || o >= max) return 0;
            d[o++] = s[i++];
        }
        if (code != 0xFF && i < n) {
            if (o >= max) return 0;
            d[o++] = 0;
        }
    }
    return o;
}

static size_t cobs_encode(const uint8_t *s, size_t n, uint8_t *d) {
    size_t o = 1, at = 0;
    uint8_t code = 1;
    for (size_t i = 0; i < n; i++) {
        if (s[i]) { d[o++] = s[i]; code++; }
        if (!s[i] || code == 0xFF) { d[at] = code; at = o++; code = 1; }
    }
    d[at] = code;
    d[o++] = 0;
    return o;
}

static uint16_t le16(const uint8_t *p) { return (uint16_t)(p[0] | p[1] << 8); }

static void handle(size_t n, void (*out)(const uint8_t *, size_t)) {
    if (n < 4 || crc16(req, n - 2) != le16(req + n - 2)) return;   /* drop: host times out */
    const uint8_t *body = req + 2;
    size_t len = n - 4, r = 3;
    uint8_t status = 0;
    switch (req[0]) {
    case 1:                                             /* PING */
        memcpy(rep + r, "PIO3", 4); r += 4; break;
    case 2:                                             /* SELECT */
        if (len == 2) hal_select(le16(body)); else status = 1;
        break;
    case 3:                                             /* RESET */
        hal_reset(); break;
    case 4: {                                           /* RUN */
        if (len < 6) { status = 1; break; }
        uint16_t div = le16(body), ntx = le16(body + 2), nc = le16(body + 4);
        if (ntx > MAX_TX || nc > MAX_CAP || !div || len != 6u + ntx) { status = 1; break; }
        hal_run(body + 6, rep + r, ntx, rep + r + ntx + 1, nc, div);
        rep[r + ntx] = (uint8_t)hal_pins(0, 0);
        r += ntx + 1u + nc;
        break;
    }
    case 5:                                             /* PINS */
        if (len == 2) {
            uint16_t v = hal_pins(body[0], body[1]);
            rep[r++] = (uint8_t)v; rep[r++] = (uint8_t)(v >> 8);
        } else status = 1;
        break;
    default:
        status = 2;
    }
    rep[0] = (uint8_t)(req[0] | 0x80); rep[1] = req[1]; rep[2] = status;
    uint16_t c = crc16(rep, r);
    rep[r++] = (uint8_t)c; rep[r++] = (uint8_t)(c >> 8);
    out(enc, cobs_encode(rep, r, enc));
}

void proto_byte(uint8_t b, void (*out)(const uint8_t *, size_t)) {
    if (b) {
        if (n_in < sizeof in) in[n_in++] = b; else overflow = 1;
        return;
    }
    if (n_in && !overflow) handle(cobs_decode(in, n_in, req, sizeof req), out);
    n_in = 0; overflow = 0;
}
