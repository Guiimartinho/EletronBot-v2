/*
 * Threads, locks, condition variables and a clock: Win32 on Windows, POSIX
 * elsewhere. Only what the SDK uses.
 */
#ifndef EB_THREAD_H_
#define EB_THREAD_H_

#ifdef _WIN32

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <process.h>
#include <stdint.h>

typedef SRWLOCK eb_mutex;
typedef CONDITION_VARIABLE eb_cond;
typedef HANDLE eb_thread;
#define EB_THREAD_FN(name) unsigned int __stdcall name(void *arg)
#define EB_THREAD_DONE 0
typedef unsigned int(__stdcall *eb_thread_fn)(void *);

static inline void eb_mutex_init(eb_mutex *m) { InitializeSRWLock(m); }
static inline void eb_mutex_destroy(eb_mutex *m) { (void)m; }
static inline void eb_mutex_lock(eb_mutex *m) { AcquireSRWLockExclusive(m); }
static inline void eb_mutex_unlock(eb_mutex *m) { ReleaseSRWLockExclusive(m); }
static inline void eb_cond_init(eb_cond *c) { InitializeConditionVariable(c); }
static inline void eb_cond_destroy(eb_cond *c) { (void)c; }
static inline void eb_cond_wait(eb_cond *c, eb_mutex *m)
{
	SleepConditionVariableSRW(c, m, INFINITE, 0);
}
/* The same, for so many milliseconds at most. */
static inline void eb_cond_wait_ms(eb_cond *c, eb_mutex *m, unsigned int ms)
{
	SleepConditionVariableSRW(c, m, ms, 0);
}
static inline void eb_cond_broadcast(eb_cond *c) { WakeAllConditionVariable(c); }

static inline int eb_thread_start(eb_thread *t, eb_thread_fn fn, void *arg)
{
	uintptr_t h = _beginthreadex(NULL, 0, fn, arg, 0, NULL);

	if (h == 0) {
		return -1;
	}
	*t = (HANDLE)h;
	return 0;
}

static inline void eb_thread_join(eb_thread t)
{
	WaitForSingleObject(t, INFINITE);
	CloseHandle(t);
}

/* Milliseconds, from an arbitrary start. */
static inline uint64_t eb_clock_ms(void)
{
	return GetTickCount64();
}

#else /* POSIX */

#include <pthread.h>
#include <stdint.h>
#include <time.h>

typedef pthread_mutex_t eb_mutex;
typedef pthread_cond_t eb_cond;
typedef pthread_t eb_thread;
#define EB_THREAD_FN(name) void *name(void *arg)
#define EB_THREAD_DONE NULL
typedef void *(*eb_thread_fn)(void *);

static inline void eb_mutex_init(eb_mutex *m) { pthread_mutex_init(m, NULL); }
static inline void eb_mutex_destroy(eb_mutex *m) { pthread_mutex_destroy(m); }
static inline void eb_mutex_lock(eb_mutex *m) { pthread_mutex_lock(m); }
static inline void eb_mutex_unlock(eb_mutex *m) { pthread_mutex_unlock(m); }
static inline void eb_cond_init(eb_cond *c) { pthread_cond_init(c, NULL); }
static inline void eb_cond_destroy(eb_cond *c) { pthread_cond_destroy(c); }
static inline void eb_cond_wait(eb_cond *c, eb_mutex *m) { pthread_cond_wait(c, m); }
static inline void eb_cond_wait_ms(eb_cond *c, eb_mutex *m, unsigned int ms)
{
	struct timespec until;

	clock_gettime(CLOCK_REALTIME, &until);
	until.tv_sec += ms / 1000 + (until.tv_nsec / 1000000 + ms % 1000) / 1000;
	until.tv_nsec = (until.tv_nsec + ms % 1000 * 1000000L) % 1000000000L;
	pthread_cond_timedwait(c, m, &until);
}
static inline void eb_cond_broadcast(eb_cond *c) { pthread_cond_broadcast(c); }

static inline int eb_thread_start(eb_thread *t, eb_thread_fn fn, void *arg)
{
	return pthread_create(t, NULL, fn, arg) == 0 ? 0 : -1;
}

static inline void eb_thread_join(eb_thread t) { pthread_join(t, NULL); }

static inline uint64_t eb_clock_ms(void)
{
	struct timespec now;

	clock_gettime(CLOCK_MONOTONIC, &now);
	return (uint64_t)now.tv_sec * 1000 + (uint64_t)now.tv_nsec / 1000000;
}

#endif

#endif /* EB_THREAD_H_ */
