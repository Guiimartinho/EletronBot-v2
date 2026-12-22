/*
 * USB device class for the ElectronBot stream (Zephyr's device_next stack).
 *
 * One vendor-specific interface with the original firmware's two bulk
 * endpoints: 0x01 (OUT, the frames) and 0x81 (IN, the status). The original
 * presented a CDC-ACM serial port around the same endpoints. No program
 * used the port, but it had Windows bind its serial driver (so the robot
 * needed Zadig) and Linux its cdc_acm driver (with ModemManager probing the
 * "modem" through the frame endpoint). Now:
 *
 *  - Windows 8.1 and later bind WinUSB by themselves: the BOS descriptor
 *    announces Microsoft OS 2.0 descriptors, whose set asks for WinUSB and
 *    gives the device an interface GUID (libusb opens the device by it);
 *  - Linux and macOS leave the interface to the program that claims it;
 *  - the original SDK still works: it claims interface 0 and uses 0x01 and
 *    0x81, with the libusb-win32 driver it needs.
 *
 * VID, PID, strings and power are the original's. bcdDevice (the original's
 * was 0x0200) tells this firmware apart, and that it knows messages.
 */
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/usb/udc.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/usb/bos.h>
#include <zephyr/usb/msos_desc.h>
#include <zephyr/usb/usbd.h>

#if defined(CONFIG_SOC_FAMILY_STM32)
#include <soc.h>
#endif

#include "protocol.h"
#include "usb_link.h"

LOG_MODULE_REGISTER(eb_usb, CONFIG_EB_LOG_LEVEL);

#define FS_BULK_MPS         64
#define HS_BULK_MPS         512

struct eb_usb_desc {
	struct usb_if_descriptor if0;
	struct usb_ep_descriptor out_ep;
	struct usb_ep_descriptor in_ep;
	struct usb_ep_descriptor hs_out_ep;
	struct usb_ep_descriptor hs_in_ep;
	struct usb_desc_header nil_desc;
};

#define EP_DESC(addr, attr, mps, interval)                 \
	{                                                  \
		.bLength = sizeof(struct usb_ep_descriptor),   \
		.bDescriptorType = USB_DESC_ENDPOINT,          \
		.bEndpointAddress = (addr),                    \
		.bmAttributes = (attr),                        \
		.wMaxPacketSize = sys_cpu_to_le16(mps),        \
		.bInterval = (interval),                       \
	}

static struct eb_usb_desc eb_desc = {
	.if0 = {
		.bLength = sizeof(struct usb_if_descriptor),
		.bDescriptorType = USB_DESC_INTERFACE,
		.bInterfaceNumber = 0,
		.bAlternateSetting = 0,
		.bNumEndpoints = 2,
		.bInterfaceClass = 0xFF, /* vendor specific */
		.bInterfaceSubClass = 0,
		.bInterfaceProtocol = 0,
		.iInterface = 0,
	},
	.out_ep = EP_DESC(EB_EP_OUT, USB_EP_TYPE_BULK, FS_BULK_MPS, 0),
	.in_ep = EP_DESC(EB_EP_IN, USB_EP_TYPE_BULK, FS_BULK_MPS, 0),
	.hs_out_ep = EP_DESC(EB_EP_OUT, USB_EP_TYPE_BULK, HS_BULK_MPS, 0),
	.hs_in_ep = EP_DESC(EB_EP_IN, USB_EP_TYPE_BULK, HS_BULK_MPS, 0),
	.nil_desc = { .bLength = 0, .bDescriptorType = 0 },
};

static const struct usb_desc_header *const eb_fs_desc[] = {
	(struct usb_desc_header *)&eb_desc.if0,
	(struct usb_desc_header *)&eb_desc.out_ep,
	(struct usb_desc_header *)&eb_desc.in_ep,
	(struct usb_desc_header *)&eb_desc.nil_desc,
};

static const struct usb_desc_header *const eb_hs_desc[] = {
	(struct usb_desc_header *)&eb_desc.if0,
	(struct usb_desc_header *)&eb_desc.hs_out_ep,
	(struct usb_desc_header *)&eb_desc.hs_in_ep,
	(struct usb_desc_header *)&eb_desc.nil_desc,
};

/*
 * Microsoft OS 2.0 descriptors (Microsoft OS 2.0 Descriptors Specification):
 * the BOS descriptor's platform capability tells Windows which vendor
 * request returns the descriptor set, and the set asks for WinUSB.
 */
#define EB_MSOS2_VENDOR_CODE 0x01
#define EB_MSOS2_WINDOWS     0x06030000UL /* Windows 8.1 and later */

/* The robot's device interface GUID. */
static const char eb_interface_guid[] = "{DF142955-4F48-4B70-8F65-8BAA37DDA6D3}";

struct eb_msos2_set {
	struct msosv2_descriptor_set_header header;
	struct msosv2_compatible_id compatible_id;
	struct msosv2_guids_property guids;
} __packed;

static struct eb_msos2_set eb_msos2 = {
	.header = {
		.wLength = sys_cpu_to_le16(sizeof(struct msosv2_descriptor_set_header)),
		.wDescriptorType = sys_cpu_to_le16(MS_OS_20_SET_HEADER_DESCRIPTOR),
		.dwWindowsVersion = sys_cpu_to_le32(EB_MSOS2_WINDOWS),
		.wTotalLength = sys_cpu_to_le16(sizeof(struct eb_msos2_set)),
	},
	.compatible_id = {
		.wLength = sys_cpu_to_le16(sizeof(struct msosv2_compatible_id)),
		.wDescriptorType = sys_cpu_to_le16(MS_OS_20_FEATURE_COMPATIBLE_ID),
		.CompatibleID = { 'W', 'I', 'N', 'U', 'S', 'B', 0x00, 0x00 },
	},
	.guids = {
		.wLength = sys_cpu_to_le16(sizeof(struct msosv2_guids_property)),
		.wDescriptorType = sys_cpu_to_le16(MS_OS_20_FEATURE_REG_PROPERTY),
		.wPropertyDataType = sys_cpu_to_le16(MS_OS_20_PROPERTY_DATA_REG_MULTI_SZ),
		.wPropertyNameLength = sys_cpu_to_le16(42),
		.PropertyName = { DEVICE_INTERFACE_GUIDS_PROPERTY_NAME },
		.wPropertyDataLength = sys_cpu_to_le16(80),
		/* bPropertyData: eb_interface_guid in UTF-16LE, set by eb_link_init() */
	},
};

/* The GUID, its terminating zero and the list's (a REG_MULTI_SZ). */
BUILD_ASSERT(2 * sizeof(eb_interface_guid) + 2 == sizeof(eb_msos2.guids.bPropertyData));

struct eb_bos_msos2 {
	struct usb_bos_platform_descriptor platform;
	struct usb_bos_capability_msos cap;
} __packed;

static const struct eb_bos_msos2 eb_bos_msos2_cap = {
	.platform = {
		.bLength = sizeof(struct eb_bos_msos2),
		.bDescriptorType = USB_DESC_DEVICE_CAPABILITY,
		.bDevCapabilityType = USB_BOS_CAPABILITY_PLATFORM,
		.bReserved = 0,
		/* D8DD60DF-4589-4CC7-9CD2-659D9E648A9F, in the specification's
		 * byte order */
		.PlatformCapabilityUUID = {
			0xDF, 0x60, 0xDD, 0xD8, 0x89, 0x45, 0xC7, 0x4C,
			0x9C, 0xD2, 0x65, 0x9D, 0x9E, 0x64, 0x8A, 0x9F,
		},
	},
	.cap = {
		.dwWindowsVersion = sys_cpu_to_le32(EB_MSOS2_WINDOWS),
		.wMSOSDescriptorSetTotalLength = sys_cpu_to_le16(sizeof(struct eb_msos2_set)),
		.bMS_VendorCode = EB_MSOS2_VENDOR_CODE,
		.bAltEnumCode = 0,
	},
};

/* With bcdUSB 0x0201 the BOS descriptor has a USB 2.0 extension too: no
 * link power management. */
static const struct usb_bos_capability_lpm eb_bos_usb20_cap = {
	.bLength = sizeof(struct usb_bos_capability_lpm),
	.bDescriptorType = USB_DESC_DEVICE_CAPABILITY,
	.bDevCapabilityType = USB_BOS_CAPABILITY_EXTENSION,
	.bmAttributes = 0,
};

static struct net_buf *eb_msos2_to_host(const struct usbd_context *const ctx,
					const struct usb_setup_packet *const setup)
{
	struct net_buf *buf;
	size_t len;

	/* The stack has the setup packet's fields in CPU order already. */
	if (setup->bRequest != EB_MSOS2_VENDOR_CODE || setup->wIndex != MS_OS_20_DESCRIPTOR_INDEX) {
		return NULL; /* stalled */
	}
	len = MIN(setup->wLength, sizeof(eb_msos2));
	buf = usbd_ep_ctrl_data_in_alloc(ctx, len);
	if (buf != NULL) {
		net_buf_add_mem(buf, &eb_msos2, len);
	}
	return buf;
}

USBD_DESC_BOS_DEFINE(eb_bos_usb20, sizeof(eb_bos_usb20_cap), &eb_bos_usb20_cap);
USBD_DESC_BOS_VREQ_DEFINE(eb_bos_msos2, sizeof(eb_bos_msos2_cap), &eb_bos_msos2_cap,
			  EB_MSOS2_VENDOR_CODE, eb_msos2_to_host, NULL);

/* Two receive buffers (the original's rxData[2][...]); a transfer lands
 * directly in one of them while the LCD is fed from the other. A message's
 * data goes from there to the microSD card, whose controller reads 16 bytes
 * at a time. */
__aligned(16) UDC_STATIC_BUF_DEFINE(eb_rx_buf0, EB_RX_XFER_BYTES);
__aligned(16) UDC_STATIC_BUF_DEFINE(eb_rx_buf1, EB_RX_XFER_BYTES);
BUILD_ASSERT(EB_MESSAGE_HEAD % 16 == 0 && EB_MESSAGE_HEAD + EB_MESSAGE_DATA < EB_RX_BUF_BYTES);
static uint8_t *const eb_rx_bufs[EB_LINK_BUFFERS] = { eb_rx_buf0, eb_rx_buf1 };

/* Buffer headers for the receive buffers (their data is external). */
UDC_BUF_POOL_VAR_DEFINE(eb_rx_pool, EB_LINK_BUFFERS, 64, sizeof(struct udc_buf_info), NULL);

K_MSGQ_DEFINE(eb_link_events, sizeof(struct eb_link_event), 16, 4);

static struct usbd_class_data *eb_class;

static void post(uint8_t type, uint8_t buf, uint16_t len, int err)
{
	const struct eb_link_event ev = { .type = type, .buf = buf, .len = len, .err = err };

	if (k_msgq_put(&eb_link_events, &ev, K_NO_WAIT) != 0) {
		LOG_ERR("event queue full, event %u lost", type);
	}
}

static uint8_t bulk_out_ep(struct usbd_class_data *const c_data)
{
	struct usbd_context *ctx = usbd_class_get_ctx(c_data);

	return usbd_bus_speed(ctx) == USBD_SPEED_HS ?
	       eb_desc.hs_out_ep.bEndpointAddress : eb_desc.out_ep.bEndpointAddress;
}

static uint8_t bulk_in_ep(struct usbd_class_data *const c_data)
{
	struct usbd_context *ctx = usbd_class_get_ctx(c_data);

	return usbd_bus_speed(ctx) == USBD_SPEED_HS ?
	       eb_desc.hs_in_ep.bEndpointAddress : eb_desc.in_ep.bEndpointAddress;
}

static int eb_class_init(struct usbd_class_data *const c_data)
{
	eb_class = c_data;

	/* The stack numbers endpoints in descriptor order, from 1 in each
	 * direction: the host SDKs expect exactly 0x01 and 0x81. */
	if (eb_desc.out_ep.bEndpointAddress != EB_EP_OUT ||
	    eb_desc.in_ep.bEndpointAddress != EB_EP_IN ||
	    eb_desc.hs_out_ep.bEndpointAddress != EB_EP_OUT ||
	    eb_desc.hs_in_ep.bEndpointAddress != EB_EP_IN) {
		LOG_ERR("bulk endpoints are 0x%02x/0x%02x, not 0x%02x/0x%02x",
			eb_desc.hs_out_ep.bEndpointAddress, eb_desc.hs_in_ep.bEndpointAddress,
			EB_EP_OUT, EB_EP_IN);
		return -EINVAL;
	}
	return 0;
}

static const void *eb_class_get_desc(struct usbd_class_data *const c_data,
				     const enum usbd_speed speed)
{
	ARG_UNUSED(c_data);

	return speed == USBD_SPEED_HS ? (const void *)eb_hs_desc : (const void *)eb_fs_desc;
}

static void eb_class_enable(struct usbd_class_data *const c_data)
{
	ARG_UNUSED(c_data);
	LOG_INF("configured");
	post(EB_LINK_CONFIGURED, 0, 0, 0);
}

static void eb_class_disable(struct usbd_class_data *const c_data)
{
	ARG_UNUSED(c_data);
	LOG_INF("unconfigured");
	post(EB_LINK_UNCONFIGURED, 0, 0, 0);
}

static int eb_class_request(struct usbd_class_data *const c_data,
			    struct net_buf *buf, int err)
{
	struct usbd_context *ctx = usbd_class_get_ctx(c_data);
	struct udc_buf_info *bi = udc_get_buf_info(buf);

	if (USB_EP_DIR_IS_IN(bi->ep)) {
		post(EB_LINK_SENT, 0, 0, err);
		return usbd_ep_buf_free(ctx, buf);
	}

	for (uint8_t i = 0; i < EB_LINK_BUFFERS; i++) {
		if (buf->__buf == eb_rx_bufs[i]) {
			post(EB_LINK_CHUNK, i, buf->len, err);
			break;
		}
	}
	net_buf_unref(buf);
	return 0;
}

static const struct usbd_class_api eb_class_api = {
	.init = eb_class_init,
	.get_desc = eb_class_get_desc,
	.enable = eb_class_enable,
	.disable = eb_class_disable,
	.request = eb_class_request,
};

USBD_DEFINE_CLASS(eb_stream, &eb_class_api, NULL, NULL);

/* Device, strings and configuration, as USB_DEVICE/App/usbd_desc.c. */
USBD_DEVICE_DEFINE(eb_usbd, DEVICE_DT_GET(DT_NODELABEL(zephyr_udc0)), EB_USB_VID, EB_USB_PID);
USBD_DESC_LANG_DEFINE(eb_lang);
USBD_DESC_MANUFACTURER_DEFINE(eb_mfr, EB_USB_MANUFACTURER);
USBD_DESC_PRODUCT_DEFINE(eb_product, EB_USB_PRODUCT);

/* Serial number: 12 hex digits computed as ST's Get_SerialNum() does. */
static uint8_t eb_sn_ascii[] = "000000000000";
static struct usbd_desc_node eb_sn = {
	.str = {
		.utype = USBD_DUT_STRING_SERIAL_NUMBER,
		.ascii7 = true,
	},
	.ptr = eb_sn_ascii,
	.bLength = USB_STRING_DESCRIPTOR_LENGTH("000000000000"),
	.bDescriptorType = USB_DESC_STRING,
};

/* Self-powered, bMaxPower 0x32 (100 mA), as the original (USBD_CDC_CfgHSDesc). */
USBD_CONFIGURATION_DEFINE(eb_fs_config, USB_SCD_SELF_POWERED, 0x32, NULL);
USBD_CONFIGURATION_DEFINE(eb_hs_config, USB_SCD_SELF_POWERED, 0x32, NULL);

static void hex_digits(uint32_t value, uint8_t *out, int n)
{
	for (int i = 0; i < n; i++) {
		uint8_t nibble = value >> 28;

		out[i] = nibble < 10 ? '0' + nibble : 'A' + nibble - 10;
		value <<= 4;
	}
}

static void make_serial_number(void)
{
#if defined(UID_BASE)
	const volatile uint32_t *uid = (const volatile uint32_t *)UID_BASE;
	uint32_t id0 = uid[0];
	uint32_t id1 = uid[1];
	uint32_t id2 = uid[2];

	id0 += id2;
	if (id0 != 0) {
		hex_digits(id0, &eb_sn_ascii[0], 8);
		hex_digits(id1, &eb_sn_ascii[8], 4);
	}
#else
	hex_digits(0x00000001, &eb_sn_ascii[0], 8);
	hex_digits(0x00000000, &eb_sn_ascii[8], 4);
#endif
}

static int add_speed(enum usbd_speed speed, struct usbd_config_node *cfg)
{
	int ret;

	ret = usbd_add_configuration(&eb_usbd, speed, cfg);
	if (ret == 0) {
		ret = usbd_register_class(&eb_usbd, "eb_stream", speed, 1);
	}
	if (ret == 0) {
		/* The class is the interface's (vendor specific). */
		ret = usbd_device_set_code_triple(&eb_usbd, speed, 0x00, 0x00, 0x00);
	}
	if (ret == 0) {
		/* USB 2.0 with a BOS descriptor, for the Microsoft OS 2.0 one. */
		ret = usbd_device_set_bcd_usb(&eb_usbd, speed, 0x0201);
	}
	return ret;
}

int eb_link_init(void)
{
	struct usbd_desc_node *const descs[] = {
		&eb_lang, &eb_mfr, &eb_product, &eb_sn, &eb_bos_usb20, &eb_bos_msos2,
	};
	int ret = 0;

	make_serial_number();
	for (size_t i = 0; i < sizeof(eb_interface_guid) - 1; i++) {
		eb_msos2.guids.bPropertyData[2 * i] = eb_interface_guid[i];
	}

	for (size_t i = 0; i < ARRAY_SIZE(descs) && ret == 0; i++) {
		ret = usbd_add_descriptor(&eb_usbd, descs[i]);
	}
	if (ret == 0 && usbd_caps_speed(&eb_usbd) == USBD_SPEED_HS) {
		ret = add_speed(USBD_SPEED_HS, &eb_hs_config);
	}
	if (ret == 0) {
		ret = add_speed(USBD_SPEED_FS, &eb_fs_config);
	}
	if (ret == 0) {
		ret = usbd_device_set_bcd_device(&eb_usbd, EB_USB_BCD_DEVICE);
	}
	if (ret == 0) {
		ret = usbd_init(&eb_usbd);
	}
	if (ret == 0) {
		ret = usbd_enable(&eb_usbd);
	}
	if (ret != 0) {
		LOG_ERR("USB device setup failed (%d)", ret);
	}
	return ret;
}

void eb_link_leave(void)
{
	int ret = usbd_disable(&eb_usbd);

	if (ret != 0) {
		LOG_ERR("cannot leave the bus (%d)", ret);
	}
}

int eb_link_wait_event(struct eb_link_event *ev, k_timeout_t timeout)
{
	return k_msgq_get(&eb_link_events, ev, timeout);
}

void eb_link_answered(void)
{
	post(EB_LINK_ANSWER, 0, 0, 0);
}

int eb_link_send(const uint8_t *data, size_t len)
{
	struct net_buf *buf;
	int ret;

	if (eb_class == NULL) {
		return -ENODEV;
	}
	buf = usbd_ep_buf_alloc(eb_class, bulk_in_ep(eb_class), len);
	if (buf == NULL) {
		return -ENOMEM;
	}
	net_buf_add_mem(buf, data, len);
	ret = usbd_ep_enqueue(eb_class, buf);
	if (ret != 0) {
		usbd_ep_buf_free(usbd_class_get_ctx(eb_class), buf);
	}
	return ret;
}

int eb_link_arm(uint8_t idx)
{
	struct net_buf *buf;
	struct udc_buf_info *bi;
	int ret;

	if (eb_class == NULL || idx >= EB_LINK_BUFFERS) {
		return -EINVAL;
	}
	buf = net_buf_alloc_with_data(&eb_rx_pool, eb_rx_bufs[idx], EB_RX_XFER_BYTES, K_NO_WAIT);
	if (buf == NULL) {
		return -ENOMEM;
	}
	net_buf_reset(buf); /* empty, with the whole buffer as room */
	bi = udc_get_buf_info(buf);
	memset(bi, 0, sizeof(*bi));
	bi->ep = bulk_out_ep(eb_class);

	ret = usbd_ep_enqueue(eb_class, buf);
	if (ret != 0) {
		net_buf_unref(buf);
	}
	return ret;
}

uint8_t *eb_link_buffer(uint8_t idx)
{
	return idx < EB_LINK_BUFFERS ? eb_rx_bufs[idx] : NULL;
}
