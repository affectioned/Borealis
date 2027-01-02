/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* Heat control for the Index headset, added to Valve's firmware 1623823641.
 *
 * The headset reads the sensor by its display chip every 5 s and does nothing with it. This dims the
 * backlight as the sensor gets hot and brings it back as it cools, by handing Valve's own brightness
 * code a smaller number. It can only ever lower the brightness.
 *
 * The sensor and brightness parts run in the video task. The console command "heat" runs in the console's
 * task and only writes single values, so nothing here needs a lock. */
#include <stdint.h>

#define TEMPS       ((volatile int16_t *)0x2001C384)  /* eighths of a degree; 0: the read failed */
#define DIM         ((volatile uint8_t *)0x2001C379)  /* ours: percent taken off. A padding byte, zero after a restart */
#define BRIGHTNESS  ((volatile float *)0x20003A80)    /* what SteamVR asked for */
#define LIGHT_ON    ((volatile uint8_t *)0x20003A7A)  /* the backlight chips are set up */
#define REDO_LIGHT  ((volatile uint8_t *)0x2001C371)  /* makes the video task set the backlight again */

#define readTemp    ((void (*)(volatile int16_t *))(0x435478 | 1))
#define logStart    ((void (*)(void))(0x42A664 | 1))
#define logPrint    ((int (*)(const char *, ...))(0x42A64E | 1))

#define MOST_EVER 80  /* never take off more than this */

/* settings changed with the console command, until the headset loses power. In memory Valve's firmware
 * doesn't use and doesn't clear, so the check decides if they are ours */
struct Live { uint32_t check; int16_t start, full; uint8_t most, mode, percent, ticks; int16_t hottest, last; };
#define LIVE ((volatile struct Live *)0x20022000)
enum { AUTO, OFF, FIXED };

/* filled in by patch_headset.py */
void heatTick(volatile int16_t *out);
void heatBrightness(void);
void heatCommand(int count, const char **words);
struct Limits { uint32_t magic; int16_t start, full; uint16_t most, spare; void *tick, *brightness, *command; };
__attribute__((section(".limits"), used)) const volatile struct Limits limits = {
	0x54414548, 8 * 65, 8 * 80, 40, 0, (void *)heatTick, (void *)heatBrightness, (void *)heatCommand};

static int fits(int start, int full, int most)
{
	return start >= 8 * 30 && start < full && full <= 8 * 100 && most >= 1 && most <= MOST_EVER;
}
static uint32_t checkOf(void)
{
	return 0x48454154u ^ (uint16_t)LIVE->start ^ (uint32_t)(uint16_t)LIVE->full << 16 ^ (uint32_t)LIVE->most << 8 ^
	       (uint32_t)LIVE->mode << 20 ^ (uint32_t)LIVE->percent << 24;
}
/* after this, the live settings are good to use */
static void ready(void)
{
	if (LIVE->check == checkOf() && fits(LIVE->start, LIVE->full, LIVE->most) && LIVE->mode <= FIXED && LIVE->percent <= MOST_EVER)
		return;
	LIVE->start = limits.start;
	LIVE->full = limits.full;
	LIVE->most = (uint8_t)limits.most;
	LIVE->mode = AUTO;
	LIVE->percent = LIVE->ticks = 0;
	LIVE->hottest = LIVE->last = 0;
	LIVE->check = checkOf();
}

/* percent to take off at this temperature: nothing up to start, then evenly more, the most from full */
static int wanted(int t)
{
	int start = LIVE->start, full = LIVE->full, most = LIVE->most;
	if (LIVE->mode != AUTO)
		return LIVE->mode == FIXED ? LIVE->percent : 0;
	return t <= start ? 0 : t >= full ? most : (t - start) * most / (full - start);
}

static void dimTo(int percent)
{
	if (percent == *DIM)
		return;
	*DIM = (uint8_t)percent;
	if (*LIGHT_ON == 1)
		*REDO_LIGHT = 1;
}

/* replaces the call that reads the sensor, every 5 s: one percent per step, so it isn't noticeable */
__attribute__((used)) void heatTick(volatile int16_t *out)
{
	readTemp(out);
	ready();
	int t = *out, dim = *DIM;
	int want = wanted(t);
	int easy = t > 0 ? wanted(t + 16) : LIVE->mode == FIXED ? want : 0;  /* 2 degrees of slack before it gets brighter, so it doesn't hunt */
	int next = want > dim ? dim + 1 : easy < dim ? dim - 1 : dim;
	LIVE->last = (int16_t)t;
	if (t > LIVE->hottest && t < 8 * 125)
		LIVE->hottest = (int16_t)t;
	uint8_t ticks = LIVE->ticks + 1;
	int minute = ticks >= 12;
	LIVE->ticks = minute ? 0 : ticks;
	if ((minute && t > 0) || (next != dim && (!dim || !next))) {
		logStart();
		logPrint("[heat] %d C, %d%% dimmer\n", t / 8, next);
	}
	dimTo(next);
}

static int same(const char *a, const char *b)
{
	while (*a && *a == *b)
		a++, b++;
	return *a == *b;
}
/* a whole number up to 999, or -1 */
static int number(const char *s)
{
	int n = 0, i = 0;
	for (; s[i] >= '0' && s[i] <= '9' && i < 3; i++)
		n = n * 10 + s[i] - '0';
	return i && !s[i] ? n : -1;
}

/* gets what Valve's console doesn't know: "heat", "heat auto", "heat off", "heat fixed 30", "heat set 65 80 40" */
__attribute__((used)) void heatCommand(int count, const char **words)
{
	if (!same(words[0], "heat")) {
		logPrint("Unknown Command %s\n", words[0]);
		return;
	}
	ready();
	const char *what = count > 1 ? words[1] : "";
	int bad = 0;
	if (count == 2 && same(what, "auto")) {
		LIVE->mode = AUTO;
	} else if (count == 2 && same(what, "off")) {
		LIVE->mode = OFF;
	} else if (count == 3 && same(what, "fixed")) {
		int n = number(words[2]);
		bad = n < 0 || n > MOST_EVER;
		if (!bad) {
			LIVE->percent = (uint8_t)n;
			LIVE->mode = FIXED;
		}
	} else if (count == 5 && same(what, "set")) {
		int start = 8 * number(words[2]), full = 8 * number(words[3]), most = number(words[4]);
		bad = !fits(start, full, most);
		if (!bad) {
			LIVE->start = (int16_t)start;
			LIVE->full = (int16_t)full;
			LIVE->most = (uint8_t)most;
			LIVE->mode = AUTO;
		}
	} else {
		bad = count > 1;
	}
	LIVE->check = checkOf();
	if (bad) {
		logPrint("heat | heat auto | heat off | heat fixed 0-80 | heat set START FULL MOST\n");
		return;
	}
	if (count > 1)
		dimTo(wanted(LIVE->last));  /* at once, to compare */
	logPrint("heat: mode %d, %d C, hottest %d, %d%% dimmer, ", LIVE->mode, LIVE->last / 8, LIVE->hottest / 8, *DIM);
	logPrint("start %d, full %d, most %d\n", LIVE->start / 8, LIVE->full / 8, LIVE->most);
}

/* replaces the four loads of BRIGHTNESS into s0; the code around it still needs r0-r3 */
__attribute__((used)) static float dimmed(void)
{
	uint32_t dim = *DIM;
	float b = *BRIGHTNESS;
	return dim && dim <= MOST_EVER ? b * (float)(100 - dim) * 0.01f : b;
}
__attribute__((naked)) void heatBrightness(void)
{
	__asm__("push {r0-r3, r12, lr}\n bl dimmed\n pop {r0-r3, r12, pc}");
}
