/*
 * Joint table and angle mapping, from the original firmware (Bsp/robot.h and
 * Robot::UpdateJointAngle in Bsp/robot.cpp).
 */
#include "joints.h"

const struct eb_joint eb_joints[EB_JOINT_COUNT] = {
	/* name              addr          servo range     model range   inverted */
	{ "head",            0x02 >> 1,  70.0f,  95.0f, -15.0f,  15.0f, true  },
	{ "left arm roll",   0x04 >> 1,  -9.0f,   3.0f,   0.0f,  30.0f, false },
	{ "left arm pitch",  0x06 >> 1, -16.0f, 117.0f, -20.0f, 180.0f, false },
	{ "right arm roll",  0x08 >> 1, 133.0f, 141.0f,   0.0f,  30.0f, true  },
	{ "right arm pitch", 0x0a >> 1,  15.0f, 150.0f, -20.0f, 180.0f, true  },
	{ "body",            0x0c >> 1,   0.0f, 180.0f, -90.0f,  90.0f, false },
};

float eb_joint_model_to_servo(const struct eb_joint *j, float model)
{
	return j->inverted ?
	       (model - j->model_min) / (j->model_max - j->model_min) *
	       (j->servo_min - j->servo_max) + j->servo_max :
	       (model - j->model_min) / (j->model_max - j->model_min) *
	       (j->servo_max - j->servo_min) + j->servo_min;
}

float eb_joint_servo_to_model(const struct eb_joint *j, float servo)
{
	return j->inverted ?
	       (j->servo_max - servo) / (j->servo_max - j->servo_min) *
	       (j->model_max - j->model_min) + j->model_min :
	       (servo - j->servo_min) / (j->servo_max - j->servo_min) *
	       (j->model_max - j->model_min) + j->model_min;
}

bool eb_joint_servo_in_range(const struct eb_joint *j, float servo)
{
	return servo >= j->servo_min && servo <= j->servo_max;
}
