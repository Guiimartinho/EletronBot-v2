/*
 * USB device class for the ElectronBot stream (Zephyr's device_next stack).
 *
 * Descriptors reproduce the original firmware's (ST USB Device Library,
 * usbd_cdc.c and USB_DEVICE/App/usbd_desc.c). Zephyr assigns endpoint
 * addresses in descriptor order, which would give the notification endpoint
 * 0x81 and the data IN endpoint 0x82; the class swaps them back in its init
 * callback, which runs right after the assignment and before the host can
 * read the descriptors, so both keep their original numbers.
 */
#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/device.h>
#include <zephyr/drivers/usb/udc.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/usb/usbd.h>
#include <zephyr/usb/class/usb_cdc.h>

#if defined(CONFIG_SOC_FAMILY_STM32)
#include <soc.h>
#endif

#include "protocol.h"
#include "usb_link.h"

LOG_MODULE_REGISTER(eb_usb, CONFIG_EB_LOG_LEVEL);

#define CDC_NOTIFY_MPS      8    /* CDC_CMD_PACKET_SIZE */
#define CDC_NOTIFY_INTERVAL 0x10 /* CDC_FS_BINTERVAL and CDC_HS_BINTERVAL */
#define FS_BULK_MPS         64
#define HS_BULK_MPS         512

struct eb_usb_desc {
	struct usb_if_descriptor if0;
	struct cdc_header_descriptor if0_header;
	struct cdc_cm_descriptor if0_cm;
	struct cdc_acm_descriptor if0_acm;
	struct cdc_union_descriptor if0_union;
	struct usb_ep_descriptor if0_int_ep;
	struct usb_ep_descriptor if0_hs_int_ep;
	struct usb_if_descriptor if1;
	struct usb_ep_descriptor if1_out_ep;
	struct usb_ep_descriptor if1_in_ep;
	struct usb_ep_descriptor if1_hs_out_ep;
	struct usb_ep_descriptor if1_hs_in_ep;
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
		.bNumEndpoints = 1,
		.bInterfaceClass = 0x02,    /* communications */
		.bInterfaceSubClass = 0x02, /* abstract control model */
		.bInterfaceProtocol = 0x01, /* AT commands (V.250) */
		.iInterface = 0,
	},
	.if0_header = {
		.bFunctionLength = sizeof(struct cdc_header_descriptor),
		.bDescriptorType = USB_DESC_CS_INTERFACE,
		.bDescriptorSubtype = 0x00, /* header */
		.bcdCDC = sys_cpu_to_le16(0x0110),
	},
	.if0_cm = {
		.bFunctionLength = sizeof(struct cdc_cm_descriptor),
		.bDescriptorType = USB_DESC_CS_INTERFACE,
		.bDescriptorSubtype = 0x01, /* call management */
		.bmCapabilities = 0x00,
		.bDataInterface = 1,
	},
	.if0_acm = {
		.bFunctionLength = sizeof(struct cdc_acm_descriptor),
		.bDescriptorType = USB_DESC_CS_INTERFACE,
		.bDescriptorSubtype = 0x02, /* abstract control management */
		.bmCapabilities = 0x02,
	},
	.if0_union = {
		.bFunctionLength = sizeof(struct cdc_union_descriptor),
		.bDescriptorType = USB_DESC_CS_INTERFACE,
		.bDescriptorSubtype = 0x06, /* union */
		.bControlInterface = 0,
		.bSubordinateInterface0 = 1,
	},
	.if0_int_ep = EP_DESC(0x82, USB_EP_TYPE_INTERRUPT, CDC_NOTIFY_MPS, CDC_NOTIFY_INTERVAL),
	.if0_hs_int_ep = EP_DESC(0x82, USB_EP_TYPE_INTERRUPT, CDC_NOTIFY_MPS, CDC_NOTIFY_INTERVAL),
	.if1 = {
		.bLength = sizeof(struct usb_if_descriptor),
		.bDescriptorType = USB_DESC_INTERFACE,
		.bInterfaceNumber = 1,
		.bAlternateSetting = 0,
		.bNumEndpoints = 2,
		.bInterfaceClass = 0x0A, /* CDC data */
		.bInterfaceSubClass = 0,
		.bInterfaceProtocol = 0,
		.iInterface = 0,
	},
	.if1_out_ep = EP_DESC(EB_EP_OUT, USB_EP_TYPE_BULK, FS_BULK_MPS, 0),
	.if1_in_ep = EP_DESC(EB_EP_IN, USB_EP_TYPE_BULK, FS_BULK_MPS, 0),
	.if1_hs_out_ep = EP_DESC(EB_EP_OUT, USB_EP_TYPE_BULK, HS_BULK_MPS, 0),
	.if1_hs_in_ep = EP_DESC(EB_EP_IN, USB_EP_TYPE_BULK, HS_BULK_MPS, 0),
	.nil_desc = { .bLength = 0, .bDescriptorType = 0 },
};

static const struct usb_desc_header *const eb_fs_desc[] = {
	(struct usb_desc_header *)&eb_desc.if0,
	(struct usb_desc_header *)&eb_desc.if0_header,
	(struct usb_desc_header *)&eb_desc.if0_cm,
	(struct usb_desc_header *)&eb_desc.if0_acm,
	(struct usb_desc_header *)&eb_desc.if0_union,
	(struct usb_desc_header *)&eb_desc.if0_int_ep,
	(struct usb_desc_header *)&eb_desc.if1,
	(struct usb_desc_header *)&eb_desc.if1_out_ep,
	(struct usb_desc_header *)&eb_desc.if1_in_ep,
	(struct usb_desc_header *)&eb_desc.nil_desc,
};

static const struct usb_desc_header *const eb_hs_desc[] = {
	(struct usb_desc_header *)&eb_desc.if0,
	(struct usb_desc_header *)&eb_desc.if0_header,
	(struct usb_desc_header *)&eb_desc.if0_cm,
	(struct usb_desc_header *)&eb_desc.if0_acm,
	(struct usb_desc_header *)&eb_desc.if0_union,
	(struct usb_desc_header *)&eb_desc.if0_hs_int_ep,
	(struct usb_desc_header *)&eb_desc.if1,
	(struct usb_desc_header *)&eb_desc.if1_hs_out_ep,
	(struct usb_desc_header *)&eb_desc.if1_hs_in_ep,
	(struct usb_desc_header *)&eb_desc.nil_desc,
};

/* Two receive buffers (the original's rxData[2][...]); a transfer lands
 * directly in one of them while the LCD is fed from the other. */
UDC_STATIC_BUF_DEFINE(eb_rx_buf0, EB_RX_XFER_BYTES);
UDC_STATIC_BUF_DEFINE(eb_rx_buf1, EB_RX_XFER_BYTES);
static uint8_t *const eb_rx_bufs[EB_LINK_BUFFERS] = { eb_rx_buf0, eb_rx_buf1 };

/* Buffer headers for the receive buffers (their data is external). */
UDC_BUF_POOL_VAR_DEFINE(eb_rx_pool, EB_LINK_BUFFERS, 64, sizeof(struct udc_buf_info), NULL);

K_MSGQ_DEFINE(eb_link_events, sizeof(struct eb_link_event), 16, 4);

/* ST's GET_LINE_CODING answer; the host SDK never asks, a serial driver might. */
static uint8_t eb_line_coding[7] = { 0x00, 0xC2, 0x01, 0x00, 0x00, 0x00, 0x08 };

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
	       eb_desc.if1_hs_out_ep.bEndpointAddress : eb_desc.if1_out_ep.bEndpointAddress;
}

static uint8_t bulk_in_ep(struct usbd_class_data *const c_data)
{
	struct usbd_context *ctx = usbd_class_get_ctx(c_data);

	return usbd_bus_speed(ctx) == USBD_SPEED_HS ?
	       eb_desc.if1_hs_in_ep.bEndpointAddress : eb_desc.if1_in_ep.bEndpointAddress;
}

static void keep_original_in_eps(struct usb_ep_descriptor *notify,
				 struct usb_ep_descriptor *data_in)
{
	if (notify->bEndpointAddress == EB_EP_IN && data_in->bEndpointAddress != EB_EP_IN) {
		uint8_t other = data_in->bEndpointAddress;

		data_in->bEndpointAddress = EB_EP_IN;
		notify->bEndpointAddress = other;
	}
}

static int eb_class_init(struct usbd_class_data *const c_data)
{
	eb_class = c_data;

	/* Interface numbers as assigned (0 and 1 when this is the only class). */
	eb_desc.if0_cm.bDataInterface = eb_desc.if1.bInterfaceNumber;
	eb_desc.if0_union.bControlInterface = eb_desc.if0.bInterfaceNumber;
	eb_desc.if0_union.bSubordinateInterface0 = eb_desc.if1.bInterfaceNumber;

	keep_original_in_eps(&eb_desc.if0_int_ep, &eb_desc.if1_in_ep);
	keep_original_in_eps(&eb_desc.if0_hs_int_ep, &eb_desc.if1_hs_in_ep);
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
		post(EB_LINK_STATUS_SENT, 0, 0, err);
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

static int eb_class_control_to_dev(struct usbd_class_data *const c_data,
				   const struct usb_setup_packet *const setup,
				   const struct net_buf *const buf)
{
	ARG_UNUSED(c_data);

	switch (setup->bRequest) {
	case SET_LINE_CODING:
		if (buf != NULL && buf->len >= sizeof(eb_line_coding)) {
			memcpy(eb_line_coding, buf->data, sizeof(eb_line_coding));
		}
		return 0;
	case SET_CONTROL_LINE_STATE:
	case 0x23: /* SEND_BREAK */
		return 0;
	default:
		return -ENOTSUP;
	}
}

static struct net_buf *eb_class_control_to_host(struct usbd_class_data *const c_data,
						const struct usb_setup_packet *const setup)
{
	struct net_buf *buf;
	size_t len;

	if (setup->bRequest != GET_LINE_CODING) {
		return NULL;
	}

	len = MIN(sizeof(eb_line_coding), setup->wLength);
	buf = usbd_ep_ctrl_data_in_alloc(usbd_class_get_ctx(c_data), len);
	if (buf != NULL) {
		net_buf_add_mem(buf, eb_line_coding, len);
	}
	return buf;
}

static const struct usbd_class_api eb_class_api = {
	.init = eb_class_init,
	.get_desc = eb_class_get_desc,
	.enable = eb_class_enable,
	.disable = eb_class_disable,
	.request = eb_class_request,
	.control_to_dev = eb_class_control_to_dev,
	.control_to_host = eb_class_control_to_host,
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

/* Self-powered, bMaxPower 0x32 (100 mA), as USBD_CDC_CfgHSDesc. */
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
		/* bDeviceClass 0x02 (CDC), bDeviceSubClass 0, bDeviceProtocol 0 */
		ret = usbd_device_set_code_triple(&eb_usbd, speed, 0x02, 0x00, 0x00);
	}
	return ret;
}

int eb_link_init(void)
{
	struct usbd_desc_node *const strings[] = { &eb_lang, &eb_mfr, &eb_product, &eb_sn };
	int ret = 0;

	make_serial_number();

	for (size_t i = 0; i < ARRAY_SIZE(strings) && ret == 0; i++) {
		ret = usbd_add_descriptor(&eb_usbd, strings[i]);
	}
	if (ret == 0 && usbd_caps_speed(&eb_usbd) == USBD_SPEED_HS) {
		ret = add_speed(USBD_SPEED_HS, &eb_hs_config);
	}
	if (ret == 0) {
		ret = add_speed(USBD_SPEED_FS, &eb_fs_config);
	}
	if (ret == 0) {
		ret = usbd_device_set_bcd_device(&eb_usbd, 0x0200);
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

int eb_link_wait_event(struct eb_link_event *ev, k_timeout_t timeout)
{
	return k_msgq_get(&eb_link_events, ev, timeout);
}

int eb_link_send_status(const uint8_t *data, size_t len)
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
