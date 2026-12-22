/*
 * Threads' stacks, in the memory that only the processor can reach (the STM32F405's CCM)
 * where there is one: the pictures need the other one, which DMA can reach too.
 */
#ifndef ELECTRONBOT_STACKS_H_
#define ELECTRONBOT_STACKS_H_

#include <zephyr/devicetree.h>
#include <zephyr/kernel.h>
#include <zephyr/linker/section_tags.h>

#if DT_HAS_CHOSEN(zephyr_dtcm)
#define EB_STACK_DEFINE(name, size) \
	static Z_KERNEL_STACK_DEFINE_IN(name, size, __dtcm_noinit_section)
#else
#define EB_STACK_DEFINE(name, size) static K_KERNEL_STACK_DEFINE(name, size)
#endif

#endif /* ELECTRONBOT_STACKS_H_ */
