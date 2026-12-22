/*
 * A file with a firmware for the robot, as its build makes it: a head, the program, and two
 * lists of what else there is to say of it, in the bootloader's format (docs/design.md of
 * MCUboot). The robot checks all of it before it uses it.
 */
#include "eb_internal.h"

#define MAGIC         0x96f3b83dU
#define HEAD_BYTES    32
#define LIST_MAGIC    0x6907
#define ITEM_SHA256   0x10

static uint32_t get_le16(const uint8_t *p)
{
	return p[0] | (uint32_t)p[1] << 8;
}

int eb_firmware_read(const uint8_t *data, size_t size, struct eb_firmware *out)
{
	uint64_t at, end;

	if (size < HEAD_BYTES || size > UINT32_MAX || eb_get_le32(data) != MAGIC) {
		return EB_ERR_INVALID;
	}
	out->version = (uint32_t)data[20] << 16 | (uint32_t)data[21] << 8 | data[22];
	/* After the head, the program and the first list comes the second one. */
	at = (uint64_t)get_le16(data + 8) + eb_get_le32(data + 12) + get_le16(data + 10);
	if (at + 4 > size || get_le16(data + at) != LIST_MAGIC) {
		return EB_ERR_INVALID;
	}
	end = at + get_le16(data + at + 2);
	for (at += 4; at + 4 <= end && end <= size; at += 4 + get_le16(data + at + 2)) {
		const uint8_t *item = data + at;

		if (get_le16(item) == ITEM_SHA256 && at + 4 + 32 <= end) {
			out->build = (uint32_t)item[4] << 24 | (uint32_t)item[5] << 16 |
				     (uint32_t)item[6] << 8 | item[7];
			return EB_OK;
		}
	}
	return EB_ERR_INVALID;
}

int eb_firmware_file(const uint8_t *data, size_t size, int *major, int *minor, int *patch)
{
	struct eb_firmware firmware;

	if (data == NULL || eb_firmware_read(data, size, &firmware) != EB_OK) {
		return EB_ERR_INVALID;
	}
	eb_version_parts(firmware.version, major, minor, patch);
	return EB_OK;
}

void eb_version_parts(uint32_t version, int *major, int *minor, int *patch)
{
	if (major != NULL) {
		*major = version >> 16 & 0xff;
	}
	if (minor != NULL) {
		*minor = version >> 8 & 0xff;
	}
	if (patch != NULL) {
		*patch = version & 0xff;
	}
}
