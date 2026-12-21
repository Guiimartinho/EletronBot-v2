/*
 * The I2C target the head talks to (the `i2c-bus` of the
 * electronbot,servodrive node).
 */
#ifndef SERVODRIVE_I2C_TARGET_H_
#define SERVODRIVE_I2C_TARGET_H_

#include <stdint.h>

/* Answer at `node_id`, the original's 8-bit form of the address. */
int sd_i2c_target_start(uint8_t node_id);

/* The 7-bit address answered now. */
uint8_t sd_i2c_target_address(void);

#endif /* SERVODRIVE_I2C_TARGET_H_ */
