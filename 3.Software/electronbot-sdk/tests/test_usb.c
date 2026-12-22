/*
 * The USB transport (src/eb_usb.c) with a libusb made here, whose bus has the
 * devices that each test plugs in: which one is the robot, what keeps it from
 * opening, transfers that fail, and a robot that restarts.
 */
#include <libusb.h>

#include "eb_internal.h"
#include "eb_test.h"

/* The interfaces of a device. */
enum kind { OURS, ORIGINAL, MOUSE, KINDS };

struct libusb_device {
	uint16_t vid, pid, release;
	uint8_t bus;
	uint8_t ports[7];
	int depth;
	enum kind kind;
	int open_result, claim_result;
	int opened;                     /* how many handles there are */
};

struct libusb_device_handle {
	struct libusb_device *dev;
	int claimed;
};

/* Everything that was taken, and has to be given back. */
static int contexts, lists, handles, configs;

static struct libusb_device *bus[8];
static int plugged;
static int init_result, transfer_result, halts;
static int transfer_short;

static struct {
	unsigned char endpoint;
	int length;
	unsigned int timeout_ms;
} last;

static void plug(struct libusb_device *dev)
{
	bus[plugged++] = dev;
}

static void unplug_all(void)
{
	plugged = 0;
	init_result = transfer_result = halts = transfer_short = 0;
	CHECK(contexts == 0 && lists == 0 && handles == 0 && configs == 0);
}

int LIBUSB_CALL libusb_init(libusb_context **ctx)
{
	if (init_result == 0) {
		*ctx = (libusb_context *)bus;
		contexts++;
	}
	return init_result;
}

void LIBUSB_CALL libusb_exit(libusb_context *ctx)
{
	CHECK(ctx == (libusb_context *)bus);
	contexts--;
}

const char *LIBUSB_CALL libusb_strerror(int code)
{
	return code == LIBUSB_ERROR_OTHER ? "something else" : "words";
}

ssize_t LIBUSB_CALL libusb_get_device_list(libusb_context *ctx, libusb_device ***list)
{
	CHECK(ctx == (libusb_context *)bus);
	*list = malloc(sizeof(bus));
	memcpy(*list, bus, sizeof(bus));
	lists++;
	return plugged;
}

void LIBUSB_CALL libusb_free_device_list(libusb_device **list, int unref)
{
	CHECK_EQ(unref, 1);
	free(list);
	lists--;
}

int LIBUSB_CALL libusb_get_device_descriptor(libusb_device *dev, struct libusb_device_descriptor *desc)
{
	memset(desc, 0, sizeof(*desc));
	desc->idVendor = dev->vid;
	desc->idProduct = dev->pid;
	desc->bcdDevice = dev->release;
	return 0;
}

uint8_t LIBUSB_CALL libusb_get_bus_number(libusb_device *dev)
{
	return dev->bus;
}

int LIBUSB_CALL libusb_get_port_numbers(libusb_device *dev, uint8_t *ports, int len)
{
	if (dev->depth > len) {
		return LIBUSB_ERROR_OVERFLOW;
	}
	memcpy(ports, dev->ports, (size_t)dev->depth);
	return dev->depth;
}

/* The interfaces of our firmware (one), the original one (a serial port) and a mouse. */
static struct libusb_config_descriptor *config_of(enum kind kind)
{
	static const struct libusb_endpoint_descriptor
		stream[] = { { .bEndpointAddress = 0x01, .bmAttributes = 2 }, { .bEndpointAddress = 0x81, .bmAttributes = 2 } },
		notify[] = { { .bEndpointAddress = 0x82, .bmAttributes = 3 } },
		moves[] = { { .bEndpointAddress = 0x81, .bmAttributes = 3 } };
	static const struct libusb_interface_descriptor
		ours = { .bInterfaceNumber = 0, .bNumEndpoints = 2, .endpoint = stream },
		control = { .bInterfaceNumber = 0, .bNumEndpoints = 1, .endpoint = notify },
		data = { .bInterfaceNumber = 1, .bNumEndpoints = 2, .endpoint = stream },
		mouse = { .bInterfaceNumber = 0, .bNumEndpoints = 1, .endpoint = moves };
	static const struct libusb_interface
		one[] = { { &ours, 1 } },
		two[] = { { &control, 1 }, { NULL, 0 }, { &data, 1 } },
		other[] = { { &mouse, 1 } };
	static struct libusb_config_descriptor configurations[KINDS] = {
		[OURS] = { .bNumInterfaces = 1, .interface = one },
		[ORIGINAL] = { .bNumInterfaces = 3, .interface = two },
		[MOUSE] = { .bNumInterfaces = 1, .interface = other },
	};

	return &configurations[kind];
}

/* A device that is not configured has no active one. */
int LIBUSB_CALL libusb_get_active_config_descriptor(libusb_device *dev, struct libusb_config_descriptor **config)
{
	if (dev->kind == ORIGINAL) {
		return LIBUSB_ERROR_NOT_FOUND;
	}
	return libusb_get_config_descriptor(dev, 0, config);
}

int LIBUSB_CALL libusb_get_config_descriptor(libusb_device *dev, uint8_t index, struct libusb_config_descriptor **config)
{
	CHECK_EQ(index, 0);
	if (dev->kind == KINDS) {
		return LIBUSB_ERROR_IO;
	}
	*config = config_of(dev->kind);
	configs++;
	return 0;
}

void LIBUSB_CALL libusb_free_config_descriptor(struct libusb_config_descriptor *config)
{
	CHECK(config != NULL);
	configs--;
}

int LIBUSB_CALL libusb_open(libusb_device *dev, libusb_device_handle **handle)
{
	if (dev->open_result != 0) {
		return dev->open_result;
	}
	*handle = malloc(sizeof(**handle));
	**handle = (struct libusb_device_handle){ dev, -1 };
	dev->opened++;
	handles++;
	return 0;
}

void LIBUSB_CALL libusb_close(libusb_device_handle *handle)
{
	handle->dev->opened--;
	handles--;
	free(handle);
}

int LIBUSB_CALL libusb_set_auto_detach_kernel_driver(libusb_device_handle *handle, int enable)
{
	CHECK(enable && handle->claimed < 0);
	return LIBUSB_ERROR_NOT_SUPPORTED;      /* as on Windows */
}

int LIBUSB_CALL libusb_claim_interface(libusb_device_handle *handle, int number)
{
	if (handle->dev->claim_result == 0) {
		handle->claimed = number;
	}
	return handle->dev->claim_result;
}

int LIBUSB_CALL libusb_release_interface(libusb_device_handle *handle, int number)
{
	CHECK_EQ(handle->claimed, number);
	return 0;
}

int LIBUSB_CALL libusb_clear_halt(libusb_device_handle *handle, unsigned char endpoint)
{
	CHECK(handle->claimed >= 0 && endpoint == last.endpoint);
	halts++;
	return 0;
}

int LIBUSB_CALL libusb_bulk_transfer(libusb_device_handle *handle, unsigned char endpoint, unsigned char *data,
				     int length, int *transferred, unsigned int timeout_ms)
{
	last.endpoint = endpoint;
	last.length = length;
	last.timeout_ms = timeout_ms;
	CHECK_EQ(handle->claimed, handle->dev->kind == ORIGINAL ? 1 : 0);
	if (transfer_result != 0) {
		return transfer_result;
	}
	*transferred = endpoint == 0x81 ? 32 : length - transfer_short;
	if (endpoint == 0x81) {
		memset(data, 0x5a, 32);
	}
	return 0;
}

/* ------------------------------------------------- the tests */

static struct libusb_device a_mouse = { .vid = 0x046d, .pid = 0xc077, .bus = 1, .ports = { 1 }, .depth = 1, .kind = MOUSE };

static struct libusb_device robot(enum kind kind, uint16_t release, uint8_t port)
{
	return (struct libusb_device){ .vid = EB_USB_VID, .pid = EB_USB_PID, .release = release, .bus = 1,
				       .ports = { 4, port }, .depth = 2, .kind = kind };
}

static struct eb_transport t;
static char error[320];

static int open_robot(void)
{
	memset(&t, 0, sizeof(t));
	error[0] = '\0';
	return eb_usb_open(&t, EB_USB_VID, EB_USB_PID, error, sizeof(error));
}

/* With either firmware, which put the stream in interfaces of their own. */
static void test_the_robot_among_other_devices(void)
{
	for (int kind = OURS; kind <= ORIGINAL; kind++) {
		struct libusb_device bot = robot((enum kind)kind, 0x0320, 2);
		unsigned char buf[512];
		size_t got = 0;

		plug(&a_mouse);
		plug(&bot);
		CHECK_EQ(open_robot(), EB_OK);
		CHECK(strcmp(t.name, "usb") == 0 && t.release == 0x0320);
		CHECK(bot.opened == 1 && a_mouse.opened == 0);
		CHECK_EQ(lists, 0);

		CHECK_EQ(t.read(t.ctx, buf, sizeof(buf), &got, 100), EB_OK);
		CHECK(last.endpoint == 0x81 && last.length == 512 && last.timeout_ms == 100);
		CHECK(got == 32 && buf[31] == 0x5a);
		CHECK_EQ(t.write(t.ctx, buf, 224, 1000), EB_OK);
		CHECK(last.endpoint == 0x01 && last.length == 224 && last.timeout_ms == 1000);
		t.close(t.ctx);
		CHECK_EQ(bot.opened, 0);
		unplug_all();
	}
}

static void test_what_keeps_it_from_opening(void)
{
	static const struct {
		int init, open, claim;
		enum kind kind;
		int result;
		const char *words;
	} cases[] = {
		{ LIBUSB_ERROR_OTHER, 0, 0, OURS, EB_ERR_NOT_FOUND, "no USB access here (libusb: something else)" },
		{ 0, 0, 0, MOUSE, EB_ERR_IO, "not an ElectronBot" },
		{ 0, 0, 0, KINDS, EB_ERR_IO, "not an ElectronBot" },
		{ 0, LIBUSB_ERROR_ACCESS, 0, OURS, EB_ERR_ACCESS, "found the robot (1001:8023)" },
		{ 0, LIBUSB_ERROR_NOT_SUPPORTED, 0, OURS, EB_ERR_DRIVER, "found the robot (1001:8023)" },
		{ 0, LIBUSB_ERROR_NO_MEM, 0, OURS, EB_ERR_NO_MEMORY, "found the robot (1001:8023)" },
		{ 0, LIBUSB_ERROR_OTHER, 0, OURS, EB_ERR_IO, "could not open it: something else" },
		{ 0, 0, LIBUSB_ERROR_BUSY, OURS, EB_ERR_BUSY, "another program" },
		{ 0, 0, LIBUSB_ERROR_OTHER, OURS, EB_ERR_IO, "interface 0: something else" },
	};

	plug(&a_mouse);
	CHECK_EQ(open_robot(), EB_ERR_NOT_FOUND);
	CHECK(strstr(error, "no robot on USB (1001:8023)") != NULL);
	unplug_all();

	for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		struct libusb_device bot = robot(cases[i].kind, 0x0320, 2);

		bot.open_result = cases[i].open;
		bot.claim_result = cases[i].claim;
		plug(&bot);
		init_result = cases[i].init;
		CHECK_EQ(open_robot(), cases[i].result);
		CHECK(strstr(error, cases[i].words) != NULL);
#if defined(_WIN32)
		CHECK((strstr(error, "Zadig") != NULL) == (cases[i].open == LIBUSB_ERROR_NOT_SUPPORTED));
#elif defined(__linux__)
		CHECK((strstr(error, "udev") != NULL) == (cases[i].open == LIBUSB_ERROR_ACCESS));
#endif
		CHECK_EQ(bot.opened, 0);
		unplug_all();           /* and nothing is left behind */
	}
}

static void test_transfers_that_fail(void)
{
	static const struct {
		int error, result, halts;
	} cases[] = {
		{ LIBUSB_ERROR_TIMEOUT, EB_ERR_TIMEOUT, 0 },
		{ LIBUSB_ERROR_NO_DEVICE, EB_ERR_DISCONNECTED, 0 },
		{ LIBUSB_ERROR_PIPE, EB_ERR_IO, 2 },
		{ LIBUSB_ERROR_IO, EB_ERR_IO, 0 },
	};
	struct libusb_device bot = robot(OURS, 0x0320, 2);
	unsigned char buf[512] = { 0 };
	size_t got = 1;

	plug(&bot);
	CHECK_EQ(open_robot(), EB_OK);
	for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		transfer_result = cases[i].error;
		halts = 0;
		CHECK_EQ(t.read(t.ctx, buf, sizeof(buf), &got, 100), cases[i].result);
		CHECK_EQ(got, 0);
		CHECK_EQ(t.write(t.ctx, buf, 100, 100), cases[i].result);
		CHECK_EQ(halts, cases[i].halts);
	}
	transfer_result = 0;
	transfer_short = 1;
	CHECK_EQ(t.write(t.ctx, buf, 100, 100), EB_ERR_IO);
	t.close(t.ctx);
	unplug_all();
}

/* It leaves the USB, and comes back as another device in the same socket. The robot next to it is
 * another one. */
static void test_a_robot_that_restarts(void)
{
	struct libusb_device neighbour = robot(OURS, 0x0310, 1);
	struct libusb_device before = robot(OURS, 0x0320, 2);
	struct libusb_device after = robot(OURS, 0x0330, 2);
	struct libusb_device behind_a_hub = robot(OURS, 0x0340, 2);
	unsigned char buf[512] = { 0 };
	unsigned int release = 0;
	size_t got;

	behind_a_hub.ports[2] = 1;
	behind_a_hub.depth = 3;
	plug(&before);
	plug(&neighbour);
	CHECK_EQ(open_robot(), EB_OK);
	CHECK_EQ(before.opened, 1);

	plugged = 0;
	plug(&neighbour);
	plug(&behind_a_hub);
	CHECK_EQ(t.reopen(t.ctx, &release), EB_ERR_NOT_FOUND);
	CHECK(before.opened == 0 && neighbour.opened == 0 && behind_a_hub.opened == 0);
	CHECK_EQ(t.read(t.ctx, buf, sizeof(buf), &got, 100), EB_ERR_DISCONNECTED);
	CHECK_EQ(got, 0);
	CHECK_EQ(t.write(t.ctx, buf, 100, 100), EB_ERR_DISCONNECTED);

	/* It is there, but not for us yet. */
	after.open_result = LIBUSB_ERROR_ACCESS;
	plug(&after);
	CHECK_EQ(t.reopen(t.ctx, &release), EB_ERR_ACCESS);
	after.open_result = 0;
	CHECK_EQ(t.reopen(t.ctx, &release), EB_OK);
	CHECK_EQ(release, 0x0330);
	CHECK(after.opened == 1 && neighbour.opened == 0 && behind_a_hub.opened == 0);
	CHECK_EQ(t.write(t.ctx, buf, 100, 100), EB_OK);

	/* Again, though it did not leave: there is one handle all the time. */
	CHECK_EQ(t.reopen(t.ctx, &release), EB_OK);
	CHECK(after.opened == 1 && handles == 1);
	t.close(t.ctx);

	/* Closed while it is away. */
	CHECK_EQ(open_robot(), EB_OK);
	plugged = 0;
	CHECK_EQ(t.reopen(t.ctx, &release), EB_ERR_NOT_FOUND);
	t.close(t.ctx);
	unplug_all();
}

int main(void)
{
	RUN(test_the_robot_among_other_devices);
	RUN(test_what_keeps_it_from_opening);
	RUN(test_transfers_that_fail);
	RUN(test_a_robot_that_restarts);
	return test_failures();
}
