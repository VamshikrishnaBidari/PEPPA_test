#ifndef PROTO_H
#define PROTO_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
/* feed one received byte; replies are written through out() */
void proto_byte(uint8_t b, void (*out)(const uint8_t *, size_t));
#ifdef __cplusplus
}
#endif
#endif
