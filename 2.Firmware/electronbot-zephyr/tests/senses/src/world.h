/*
 * A robot that is left alone, dances, or is in somebody's hands, and what its motion sensor
 * says of it: a rigid body with gravity, seen by an MPU6050 with its noise, its errors and its
 * 10 Hz filter. Plain C, so it also runs outside the tests.
 */
#ifndef WORLD_H_
#define WORLD_H_

#include <stdbool.h>
#include <stdint.h>

enum scene {
	ON_THE_TABLE,       /* nobody touches it */
	TYPING,             /* somebody types on the same table */
	KNOCKS,             /* and hits it, about once a second */
	DANCE,              /* its own joints move */
	TURNED,             /* somebody turns it on the table, without lifting it */
	LIFT,               /* a hand takes it up, for about 0.7 s */
	IN_A_HAND,          /* and holds it */
	WALK,               /* and walks with it */
	SHAKE,
	SCENES
};

struct world {
	uint32_t seed;
	enum scene scene;
	double t;               /* of this scene, in seconds */
	double r[3][3];         /* from the robot's axes to the room's */
	double drift[3], shove[3];      /* what a hand does: slow random turns and pushes */
	double ring_a, ring_w, ring_f, ring_t, next;   /* a knock: how hard, and how it rings */
	double along[3], lean[3], beat; /* shaking: the way, and how often */
	double strength;        /* 0 gentle, 1 rough */
	double yaw;             /* the waist's turn, degrees per second */
	double low[2][6];       /* the sensor's filter */
	double error[6];        /* what it adds: 3 g, 3 degrees per second */
};

/* Standing, with a sensor of its own errors. */
void world_init(struct world *w, uint32_t seed);

/* From now on, this happens. Put down again, it stands. */
void world_go(struct world *w, enum scene scene);

/* 20 ms later: what the sensor says, in the robot's axes, in g and degrees per second. */
void world_next(struct world *w, float accel[3], float rate[3]);

/* Its own joints move. */
bool world_moving(const struct world *w);

#endif /* WORLD_H_ */
