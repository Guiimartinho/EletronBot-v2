/*
 * The emulated joint: a geared DC motor driven by the H-bridge PWM, and the
 * potentiometer on its output shaft.
 */
#ifndef PLANT_H_
#define PLANT_H_

/* Start at `angle` degrees, at rest, and feed the potentiometer ADC. */
void plant_init(double angle);

/* The joint's angle (degrees) and speed (degrees per second) now. */
double plant_angle(void);
double plant_speed(void);

#endif /* PLANT_H_ */
