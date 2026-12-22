/*
 * "usb": the robot over USB, on libusb-1.0.
 *
 *   Windows  WinUSB. The robot's current firmware asks Windows for WinUSB
 *            itself (Microsoft OS 2.0 descriptors), so there is nothing to
 *            install. A robot with the original firmware needs WinUSB bound
 *            once with Zadig.
 *   Linux    usbfs. Opening the robot needs the udev rule in udev/ (or
 *            root). With the original firmware the kernel's cdc_acm driver
 *            holds the interface; it is detached when the robot is opened.
 *   macOS    IOKit, nothing to install.
 *
 * The stream interface is the one with bulk endpoints 0x01 and 0x81:
 * interface 0 on the current firmware, 1 on the original one.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <libusb.h>

#include "eb_internal.h"

#define PORTS 8

struct usb_link {
	libusb_context *ctx;
	libusb_device_handle *handle;    /* NULL: the robot restarts */
	int interface;
	uint16_t vid, pid;
	uint8_t where[PORTS];            /* the bus, and the port of each hub on the way */
	int where_len;
};

static int map_error(int r)
{
	switch (r) {
	case LIBUSB_SUCCESS:
		return EB_OK;
	case LIBUSB_ERROR_TIMEOUT:
		return EB_ERR_TIMEOUT;
	case LIBUSB_ERROR_NO_DEVICE:
		return EB_ERR_DISCONNECTED;
	case LIBUSB_ERROR_ACCESS:
		return EB_ERR_ACCESS;
	case LIBUSB_ERROR_BUSY:
		return EB_ERR_BUSY;
	case LIBUSB_ERROR_NOT_SUPPORTED:
		return EB_ERR_DRIVER;
	case LIBUSB_ERROR_NO_MEM:
		return EB_ERR_NO_MEMORY;
	default:
		return EB_ERR_IO;
	}
}

static int usb_read(void *ctx, uint8_t *buf, size_t size, size_t *got, unsigned int timeout_ms)
{
	struct usb_link *u = ctx;
	int n = 0;
	int r = u->handle == NULL ? LIBUSB_ERROR_NO_DEVICE :
		libusb_bulk_transfer(u->handle, EB_EP_IN, buf, (int)size, &n, timeout_ms);

	*got = (size_t)n;
	if (r == LIBUSB_ERROR_PIPE) {
		libusb_clear_halt(u->handle, EB_EP_IN);
	}
	return map_error(r);
}

static int usb_write(void *ctx, const uint8_t *data, size_t len, unsigned int timeout_ms)
{
	struct usb_link *u = ctx;
	int n = 0;
	int r = u->handle == NULL ? LIBUSB_ERROR_NO_DEVICE :
		libusb_bulk_transfer(u->handle, EB_EP_OUT, (unsigned char *)data, (int)len, &n,
				     timeout_ms);

	if (r == LIBUSB_ERROR_PIPE) {
		libusb_clear_halt(u->handle, EB_EP_OUT);
	}
	if (r == LIBUSB_SUCCESS && (size_t)n != len) {
		return EB_ERR_IO;
	}
	return map_error(r);
}

static void let_go(struct usb_link *u)
{
	if (u->handle != NULL) {
		libusb_release_interface(u->handle, u->interface);
		libusb_close(u->handle);
		u->handle = NULL;
	}
}

static void usb_close(void *ctx)
{
	struct usb_link *u = ctx;

	let_go(u);
	libusb_exit(u->ctx);
	free(u);
}

/* The interface with bulk OUT 0x01 and bulk IN 0x81, or -1. */
static int stream_interface(libusb_device *dev)
{
	struct libusb_config_descriptor *cfg;
	int found = -1;

	if (libusb_get_active_config_descriptor(dev, &cfg) != LIBUSB_SUCCESS &&
	    libusb_get_config_descriptor(dev, 0, &cfg) != LIBUSB_SUCCESS) {
		return -1;
	}
	for (int i = 0; i < cfg->bNumInterfaces && found < 0; i++) {
		const struct libusb_interface_descriptor *alt;
		int in = 0, out = 0;

		if (cfg->interface[i].num_altsetting < 1) {
			continue;
		}
		alt = &cfg->interface[i].altsetting[0];
		for (int e = 0; e < alt->bNumEndpoints; e++) {
			const struct libusb_endpoint_descriptor *ep = &alt->endpoint[e];

			if ((ep->bmAttributes & 0x03) != LIBUSB_TRANSFER_TYPE_BULK) {
				continue;
			}
			in |= ep->bEndpointAddress == EB_EP_IN;
			out |= ep->bEndpointAddress == EB_EP_OUT;
		}
		if (in && out) {
			found = alt->bInterfaceNumber;
		}
	}
	libusb_free_config_descriptor(cfg);
	return found;
}

static void explain_open_failure(int r, uint16_t vid, uint16_t pid, char *err, size_t errlen)
{
#if defined(_WIN32)
	if (r == LIBUSB_ERROR_NOT_SUPPORTED || r == LIBUSB_ERROR_NOT_FOUND) {
		snprintf(err, errlen,
			 "found the robot (%04x:%04x) but Windows has not given it the WinUSB "
			 "driver: flash the current firmware (it asks for WinUSB itself) or bind "
			 "WinUSB to it once with Zadig",
			 vid, pid);
		return;
	}
#elif defined(__linux__)
	if (r == LIBUSB_ERROR_ACCESS) {
		snprintf(err, errlen,
			 "found the robot (%04x:%04x) but may not open it: install "
			 "udev/70-electronbot.rules from the SDK in /etc/udev/rules.d, then plug "
			 "the robot in again",
			 vid, pid);
		return;
	}
#endif
	snprintf(err, errlen, "found the robot (%04x:%04x) but could not open it: %s", vid, pid,
		 libusb_strerror(r));
}

/* Which socket a device is in. Returns the length. */
static int where_is(libusb_device *dev, uint8_t where[PORTS])
{
	int n = libusb_get_port_numbers(dev, where + 1, PORTS - 1);

	where[0] = libusb_get_bus_number(dev);
	return n > 0 ? n + 1 : 1;
}

/* Find the robot and open it: the first one, or, if it has been open before, the one in the
 * same socket. */
static int attach(struct usb_link *u, unsigned int *release, char *err, size_t errlen)
{
	const uint16_t vid = u->vid, pid = u->pid;
	libusb_device **list = NULL;
	libusb_device *dev = NULL;
	libusb_device_handle *handle = NULL;
	ssize_t count;
	int iface = -1;
	int r;

	count = libusb_get_device_list(u->ctx, &list);
	for (ssize_t i = 0; i < count && dev == NULL; i++) {
		struct libusb_device_descriptor desc;
		uint8_t where[PORTS];
		int len = where_is(list[i], where);

		if (libusb_get_device_descriptor(list[i], &desc) == LIBUSB_SUCCESS &&
		    desc.idVendor == vid && desc.idProduct == pid &&
		    (u->where_len == 0 ||
		     (len == u->where_len && memcmp(where, u->where, (size_t)len) == 0))) {
			dev = list[i];
			*release = desc.bcdDevice;
			memcpy(u->where, where, sizeof(where));
			u->where_len = len;
		}
	}
	if (dev == NULL) {
		snprintf(err, errlen,
			 "no robot on USB (%04x:%04x): check the cable and that the robot's "
			 "firmware runs",
			 vid, pid);
		r = EB_ERR_NOT_FOUND;
		goto fail;
	}

	iface = stream_interface(dev);
	if (iface < 0) {
		snprintf(err, errlen,
			 "USB device %04x:%04x has no bulk endpoints 0x01 and 0x81: not an ElectronBot?",
			 vid, pid);
		r = EB_ERR_IO;
		goto fail;
	}

	r = libusb_open(dev, &handle);
	if (r != LIBUSB_SUCCESS) {
		explain_open_failure(r, vid, pid, err, errlen);
		r = map_error(r);
		goto fail;
	}
	/* Linux: let go of cdc_acm (original firmware); elsewhere a no-op. */
	libusb_set_auto_detach_kernel_driver(handle, 1);
	r = libusb_claim_interface(handle, iface);
	if (r != LIBUSB_SUCCESS) {
		if (r == LIBUSB_ERROR_BUSY) {
			snprintf(err, errlen, "another program has the robot open");
		} else {
			snprintf(err, errlen, "could not claim the robot's interface %d: %s", iface,
				 libusb_strerror(r));
		}
		r = map_error(r);
		goto fail;
	}
	libusb_free_device_list(list, 1);
	u->handle = handle;
	u->interface = iface;
	return EB_OK;

fail:
	if (handle != NULL) {
		libusb_close(handle);
	}
	if (list != NULL) {
		libusb_free_device_list(list, 1);
	}
	return r;
}

static int usb_reopen(void *ctx, unsigned int *release)
{
	struct usb_link *u = ctx;
	char err[320];

	let_go(u);
	return attach(u, release, err, sizeof(err));
}

int eb_usb_open(struct eb_transport *t, uint16_t vid, uint16_t pid, char *err, size_t errlen)
{
	struct usb_link *u = calloc(1, sizeof(*u));
	int r;

	if (u == NULL) {
		snprintf(err, errlen, "out of memory");
		return EB_ERR_NO_MEMORY;
	}
	u->vid = vid;
	u->pid = pid;
	r = libusb_init(&u->ctx);
	if (r != LIBUSB_SUCCESS) {
		/* For example a container with no /dev/bus/usb: no robot here. */
		snprintf(err, errlen, "no USB access here (libusb: %s)", libusb_strerror(r));
		free(u);
		return EB_ERR_NOT_FOUND;
	}
	r = attach(u, &t->release, err, errlen);
	if (r != EB_OK) {
		usb_close(u);
		return r;
	}
	t->name = "usb";
	t->read = usb_read;
	t->write = usb_write;
	t->close = usb_close;
	t->reopen = usb_reopen;
	t->ctx = u;
	return EB_OK;
}
