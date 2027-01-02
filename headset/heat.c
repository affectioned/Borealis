/* This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at https://mozilla.org/MPL/2.0/. */

/* Heat control for the Index headset, added to Valve's firmware 1623823641.
 *
 * The headset reads the sensor by its display chip every 5 s and does nothing with it. This dims the
 * backlight as the sensor gets hot and brings it back as it cools, by handing Valve's own brightness
 * code a smaller number. It can only ever lower the brightness.
 *
 * Runs in the video task only, so nothing here needs a lock. */
#include <stdint.h>

#define TEMPS       ((volatile int16_t *)0x2001C384)  /* eighths of a degree; 0: the read failed */
#define DIM         ((volatile uint8_t *)0x2001C379)  /* ours: percent taken off. A padding byte, zero after a restart */
#define BRIGHTNESS  ((volatile float *)0x20003A80)    /* what SteamVR asked for */
#define LIGHT_ON    ((volatile uint8_t *)0x20003A7A)  /* the backlight chips are set up */
#define REDO_LIGHT  ((volatile uint8_t *)0x2001C371)  /* makes the video task set the backlight again */

#define readTemp    ((void (*)(volatile int16_t *))(0x435478 | 1))
#define logStart    ((void (*)(void))(0x42A664 | 1))
#define logPrint    ((int (*)(const char *, ...))(0x42A64E | 1))

/* filled in by patch_headset.py */
void heatTick(volatile int16_t *out);
void heatBrightness(void);
struct Limits { uint32_t magic; int16_t start, full; uint16_t most, spare; void *tick, *brightness; };
__attribute__((section(".limits"), used)) const volatile struct Limits limits = {
	0x54414548, 8 * 65, 8 * 80, 40, 0, (void *)heatTick, (void *)heatBrightness};

/* percent to take off at this temperature: nothing up to start, then evenly more, the most from full */
static int wanted(int t)
{
	int start = limits.start, full = limits.full, most = limits.most;
	return t <= start ? 0 : t >= full ? most : (t - start) * most / (full - start);
}

/* replaces the call that reads the sensor, every 5 s: one percent per step, so it isn't noticeable */
void heatTick(volatile int16_t *out)
{
	readTemp(out);
	int t = *out, dim = *DIM;
	int want = wanted(t);
	int easy = t > 0 ? wanted(t + 16) : 0;  /* 2 degrees of slack before it gets brighter, so it doesn't hunt */
	int next = want > dim ? dim + 1 : easy < dim ? dim - 1 : dim;
	if (next == *DIM)
		return;
	if (!*DIM || !next) {
		logStart();
		logPrint(next ? "[heat] %d C, dimming\n" : "[heat] %d C, full brightness again\n", t / 8);
	}
	*DIM = (uint8_t)next;
	if (*LIGHT_ON == 1)
		*REDO_LIGHT = 1;
}

/* replaces the four loads of BRIGHTNESS into s0; the code around it still needs r0-r3 */
__attribute__((used)) static float dimmed(void)
{
	uint32_t dim = *DIM;
	float b = *BRIGHTNESS;
	return dim && dim <= limits.most ? b * (float)(100 - dim) * 0.01f : b;
}
__attribute__((naked)) void heatBrightness(void)
{
	__asm__("push {r0-r3, r12, lr}\n bl dimmed\n pop {r0-r3, r12, pc}");
}
