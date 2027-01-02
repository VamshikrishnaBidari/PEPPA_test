#ifndef HAL_H
#define HAL_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
void hal_select(uint16_t project);
void hal_reset(void);
/* start pad capture, do one CS-low SPI frame (if ntx), wait until both end */
void hal_run(const uint8_t *tx, uint8_t *rx, size_t ntx, uint8_t *cap, size_t ncap, uint16_t div);
uint16_t hal_pins(uint8_t drive_mask, uint8_t value);  /* uio[7:0] | irq_any<<8 | irq1<<9 */
#ifdef __cplusplus
}
#endif
#endif
