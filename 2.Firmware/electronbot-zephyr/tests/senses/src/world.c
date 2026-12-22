#include <math.h>
#include <string.h>

#include "world.h"

#define DT      0.001           /* the body moves on in steps of 1 ms */
#define TURN    0.017453292519943295

static double uniform(struct world *w)
{
	w->seed = w->seed * 1664525U + 1013904223U;
	return (w->seed >> 8) / 16777216.0;
}

static double between(struct world *w, double low, double high)
{
	return low + (high - low) * uniform(w);
}

static double normal(struct world *w)
{
	double sum = 0.0;

	for (int i = 0; i < 12; i++) {
		sum += uniform(w);
	}
	return sum - 6.0;
}

static void direction(struct world *w, double out[3])
{
	double size = 0.0;

	for (int i = 0; i < 3; i++) {
		out[i] = normal(w);
		size += out[i] * out[i];
	}
	size = sqrt(size) + 1e-9;
	for (int i = 0; i < 3; i++) {
		out[i] /= size;
	}
}

static void stand(struct world *w)
{
	double yaw = between(w, 0.0, 6.28), slope = between(w, -2.0, 2.0) * TURN;
	double c = cos(yaw), s = sin(yaw), cs = cos(slope), ss = sin(slope);
	double r[3][3] = { { c * cs, -s, c * ss }, { s * cs, c, s * ss }, { -ss, 0.0, cs } };

	memcpy(w->r, r, sizeof(r));
}

void world_init(struct world *w, uint32_t seed)
{
	memset(w, 0, sizeof(*w));
	w->seed = seed * 2654435761U + 12345U;
	for (int i = 0; i < 3; i++) {
		w->error[i] = between(w, -0.05, 0.05);
		w->error[3 + i] = between(w, -15.0, 15.0);
	}
	stand(w);
	w->strength = uniform(w);
	for (int i = 0; i < 2; i++) {
		w->low[i][2] = 1.0;
	}
}

void world_go(struct world *w, enum scene scene)
{
	bool lifted = w->scene >= LIFT && scene < LIFT;

	w->scene = scene;
	w->t = 0.0;
	w->strength = uniform(w);
	w->next = between(w, 0.0, 0.5);
	w->ring_t = 1.0;
	direction(w, w->along);
	direction(w, w->lean);
	w->beat = between(w, 2.5, 5.0);
	if (lifted) {
		stand(w);
		w->next = 0.0;          /* it touches the table */
	}
	if (scene < LIFT) {
		memset(w->drift, 0, sizeof(w->drift));
		memset(w->shove, 0, sizeof(w->shove));
	}
}

bool world_moving(const struct world *w)
{
	return w->scene == DANCE;
}

/* A slow random walk that comes back: about `size`, changing within `tau` seconds. */
static void wander(struct world *w, double v[3], double size, double tau)
{
	for (int i = 0; i < 3; i++) {
		v[i] += -v[i] * DT / tau + size * sqrt(2.0 * DT / tau) * normal(w);
	}
}

/* A knock, that rings: `a` in g, `turn` in degrees per second. */
static void knock(struct world *w, double a, double turn, double every)
{
	if (w->t >= w->next) {
		w->next = w->t + between(w, 0.5, 1.5) * every;
		w->ring_t = 0.0;
		w->ring_a = a * between(w, 0.5, 1.0);
		w->ring_w = turn * between(w, 0.5, 1.0);
		w->ring_f = between(w, 20.0, 60.0);
		direction(w, w->along);
		direction(w, w->lean);
	}
}

static void step(struct world *w, double out[6])
{
	double accel[3] = { 0 };        /* in the robot's axes, without gravity, in g */
	double rate[3] = { 0 };         /* degrees per second */
	double how = w->strength;
	double r[3][3];

	switch (w->scene) {
	case TYPING:
		knock(w, 0.06 + 0.10 * how, 3.0 + 4.0 * how, 0.2);
		break;
	case KNOCKS:
		knock(w, 0.6 + 2.4 * how, 20.0 + 50.0 * how, 1.0);
		break;
	case DANCE: {
		/* The waist goes to and fro; at each step the arms shake the body. */
		double f = 0.4 + 0.8 * how;

		w->yaw = (120.0 + 130.0 * how) * sin(6.2832 * f * w->t);
		knock(w, 0.15 + 0.15 * how, 8.0 + 14.0 * how, 0.5 / f);
		w->ring_f = 6.0;
		rate[2] = w->yaw;
		accel[0] = 0.03 * pow(w->yaw * TURN, 2) / 9.81;
		break;
	}
	case TURNED:
		rate[2] = (60.0 + 120.0 * how) * sin(6.2832 * 0.7 * w->t);
		wander(w, w->shove, 0.02, 0.05);
		break;
	case LIFT: {
		/* 15 to 35 cm up, starting and ending gently. */
		double T = 0.7, u = w->t < T ? w->t / T : 1.0;

		accel[2] = (0.15 + 0.2 * how) / (T * T) * (60 * u - 180 * u * u + 120 * u * u * u) / 9.81;
		wander(w, w->drift, 14.0 + 24.0 * how, 0.2);
		wander(w, w->shove, 0.05, 0.08);
		break;
	}
	case IN_A_HAND:
		wander(w, w->drift, 3.0 + 12.0 * how, 0.25);
		wander(w, w->shove, 0.02 + 0.04 * how, 0.10);
		break;
	case WALK:
		wander(w, w->drift, 15.0 + 15.0 * how, 0.20);
		wander(w, w->shove, 0.06, 0.08);
		accel[2] = (0.15 + 0.2 * how) * sin(6.2832 * 1.9 * w->t);
		break;
	case SHAKE:
		wander(w, w->drift, 30.0, 0.15);
		wander(w, w->shove, 0.15, 0.05);
		for (int i = 0; i < 3; i++) {
			accel[i] = (1.3 + 1.5 * how) * sin(6.2832 * w->beat * w->t) * w->along[i];
			rate[i] = 90.0 * cos(6.2832 * w->beat * w->t) * w->lean[i];
		}
		break;
	default:
		break;
	}
	if (w->ring_t < 0.6) {
		double lasts = w->scene == DANCE ? 0.12 : 0.045;
		double fade = exp(-w->ring_t / lasts);

		for (int i = 0; i < 3; i++) {
			accel[i] += w->ring_a * fade * sin(6.2832 * w->ring_f * w->ring_t) * w->along[i];
			rate[i] += w->ring_w * fade * cos(6.2832 * 9.0 * w->ring_t) * w->lean[i];
		}
		w->ring_t += DT;
	}
	for (int i = 0; i < 3; i++) {
		accel[i] += w->shove[i];
		rate[i] += w->drift[i];
	}

	/* On the table it does not stay where a knock leans it. */
	memcpy(r, w->r, sizeof(r));
	if (w->scene >= LIFT) {
		for (int i = 0; i < 3; i++) {
			double x = r[i][0], y = r[i][1], z = r[i][2];
			double a = rate[0] * TURN * DT, b = rate[1] * TURN * DT, c = rate[2] * TURN * DT;

			w->r[i][0] = x + y * c - z * b;
			w->r[i][1] = y + z * a - x * c;
			w->r[i][2] = z + x * b - y * a;
		}
		for (int j = 0; j < 3; j++) {   /* still a rotation */
			double n = 0.0;

			for (int k = 0; k < j; k++) {
				double d = w->r[0][j] * w->r[0][k] + w->r[1][j] * w->r[1][k] + w->r[2][j] * w->r[2][k];

				for (int i = 0; i < 3; i++) {
					w->r[i][j] -= d * w->r[i][k];
				}
			}
			for (int i = 0; i < 3; i++) {
				n += w->r[i][j] * w->r[i][j];
			}
			for (int i = 0; i < 3; i++) {
				w->r[i][j] /= sqrt(n);
			}
		}
	}
	for (int i = 0; i < 3; i++) {
		out[i] = accel[i] + r[2][i];    /* the table, or the hand, pushes it up */
		out[3 + i] = rate[i];
	}
	w->t += DT;
}

void world_next(struct world *w, float accel[3], float rate[3])
{
	const double k = 1.0 - exp(-DT * 6.2832 * 15.6);        /* two of them: 10 Hz */
	double now[6];

	for (int n = 0; n < 20; n++) {
		step(w, now);
		for (int i = 0; i < 6; i++) {
			w->low[0][i] += k * (now[i] - w->low[0][i]);
			w->low[1][i] += k * (w->low[0][i] - w->low[1][i]);
		}
	}
	for (int i = 0; i < 3; i++) {
		accel[i] = (float)(w->low[1][i] + w->error[i] + 0.0015 * normal(w));
		rate[i] = (float)(w->low[1][3 + i] + w->error[3 + i] + 0.04 * normal(w));
	}
}
