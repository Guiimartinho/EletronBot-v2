/*
 * Position feedback: the potentiometer on the joint's output shaft, read by
 * a 12-bit ADC channel as on the original board (ADC_IN4, PA4).
 */
#ifndef SERVODRIVE_POT_H_
#define SERVODRIVE_POT_H_

int sd_pot_init(void);

/* One reading in ADC counts, or a negative error. */
int sd_pot_read(void);

#endif /* SERVODRIVE_POT_H_ */
