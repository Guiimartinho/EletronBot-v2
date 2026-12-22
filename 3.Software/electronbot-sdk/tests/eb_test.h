/*
 * The smallest test harness: CHECK and CHECK_EQ report and count failures,
 * RUN runs a test function and prints PASS or FAIL. main() returns
 * test_failures() so ctest sees the result.
 */
#ifndef EB_TEST_H_
#define EB_TEST_H_

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#endif

static int eb_test_failures;
static const char *eb_test_name = "";

#define CHECK(cond)                                                                    \
	do {                                                                           \
		if (!(cond)) {                                                         \
			fprintf(stderr, "%s:%d: %s: CHECK(%s) failed\n", __FILE__,     \
				__LINE__, eb_test_name, #cond);                        \
			eb_test_failures++;                                            \
		}                                                                      \
	} while (0)

#define CHECK_EQ(actual, expected)                                                     \
	do {                                                                           \
		long long a_ = (long long)(actual), e_ = (long long)(expected);        \
		if (a_ != e_) {                                                        \
			fprintf(stderr, "%s:%d: %s: %s is %lld, expected %lld (%s)\n",   \
				__FILE__, __LINE__, eb_test_name, #actual, a_, e_,     \
				#expected);                                            \
			eb_test_failures++;                                            \
		}                                                                      \
	} while (0)

#define RUN(test)                                                                      \
	do {                                                                           \
		int before_ = eb_test_failures;                                        \
		eb_test_name = #test;                                                  \
		test();                                                                \
		printf("%s %s\n", eb_test_failures == before_ ? "PASS" : "FAIL", #test); \
	} while (0)

static inline int test_failures(void)
{
	printf("%s\n", eb_test_failures == 0 ? "all passed" : "FAILED");
	return eb_test_failures != 0;
}

/* Set an environment variable for this process. */
static inline void test_setenv(const char *name, const char *value)
{
#ifdef _WIN32
	_putenv_s(name, value);
	/* The process environment, which the SDK reads. */
	SetEnvironmentVariableA(name, value[0] != '\0' ? value : NULL);
#else
	if (value[0] == '\0') {
		unsetenv(name);
	} else {
		setenv(name, value, 1);
	}
#endif
}

/* A frame where every byte says where it is. */
static inline void test_fill_frame(unsigned char *frame, size_t len, unsigned int seed)
{
	for (size_t i = 0; i < len; i++) {
		frame[i] = (unsigned char)((i * 7u + seed * 31u + (i >> 9)) & 0xff);
	}
}

#endif /* EB_TEST_H_ */
