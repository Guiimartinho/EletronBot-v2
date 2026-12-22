/*
 * Zephyr's driver for the card uses ST's, and two of ST's functions are not made for a robot
 * that has other things to do, nor for a card that anybody can take out. The linker puts these
 * two in their place (CMakeLists.txt).
 */
#include <soc.h>
#include <zephyr/kernel.h>

HAL_StatusTypeDef __real_HAL_SD_ReadBlocks_DMA(SD_HandleTypeDef *sd, uint8_t *data, uint32_t first,
					       uint32_t count);
HAL_SD_CardStateTypeDef __real_HAL_SD_GetCardState(SD_HandleTypeDef *sd);

/*
 * When the last of the data is in, an interrupt sends the card another command: to stop. If
 * other threads took the processor for as long as that, half a millisecond, right after the
 * command to read, then ST's function finds the answer to the other one, and takes a good card
 * for one that is gone. So nothing comes in between: it is about 10 us.
 */
HAL_StatusTypeDef __wrap_HAL_SD_ReadBlocks_DMA(SD_HandleTypeDef *sd, uint8_t *data, uint32_t first,
					       uint32_t count)
{
	unsigned int key = irq_lock();
	HAL_StatusTypeDef ret = __real_HAL_SD_ReadBlocks_DMA(sd, data, first, count);

	irq_unlock(key);
	return ret;
}

/*
 * After each transfer Zephyr's driver asks the card whether it is ready, until it is. One that
 * was taken out never is, so it would ask for ever. The next transfer finds out that it is gone.
 */
HAL_SD_CardStateTypeDef __wrap_HAL_SD_GetCardState(SD_HandleTypeDef *sd)
{
	HAL_SD_CardStateTypeDef state;

	sd->ErrorCode = HAL_SD_ERROR_NONE;
	state = __real_HAL_SD_GetCardState(sd);
	return (sd->ErrorCode & HAL_SD_ERROR_CMD_RSP_TIMEOUT) != 0 ? HAL_SD_CARD_TRANSFER : state;
}
