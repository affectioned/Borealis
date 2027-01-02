#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Adds heat control to Valve's own Index headset firmware.

    patch_headset.py VALVE.fw OUT.fw [--start 65] [--full 80] [--most 40]

Above --start degrees (at the display chip) the screens dim slowly, down to --most percent less at
--full degrees, and come back as it cools. Works on the copy that SteamVR installs:
SteamVR/drivers/indexhmd/resources/firmware/g55/watchman_v3_app_20210615_v1623823641.fw
It only writes OUT.fw. It doesn't touch the headset."""
import argparse, hashlib, os, struct, sys, time, zlib

BASE = 0x412000
ROOM = 0x32000
SHA = 'df31ea8f31a1e5c14b5ca6f9a6f4296b22875be7a486748b67e5d88ec8a5839f'          # the unpacked 2021-06-15 firmware
HERE = os.path.dirname(os.path.abspath(__file__))
# where it goes in: address, what Valve has there, which of ours is called instead
SENSOR = (0x41EC34, '16f020fc')
COMMAND = (0x42AA2C, '3168bde8f0470aa0fff70bbe')  # its answer to an unknown console command
LIGHT = [(a, '94ed090a') for a in (0x42F984, 0x42F992, 0x42FE02, 0x42FE18)]


class PatchError(Exception):
    pass


def unpack(fw):
    if len(fw) < 56:
        raise PatchError('not a firmware file')
    p, foot = fw[:-56], fw[-56:]
    magic, _, n, crc = struct.unpack_from('<4I', foot)
    if magic != 0xC0DEA1DE or n != len(p) or crc != zlib.crc32(p) or struct.unpack_from('<I', foot, 52)[0] != zlib.crc32(foot[:52] + bytes(4)):
        raise PatchError('not a firmware file, or damaged')
    return zlib.decompress(p), foot


def pack(raw, foot):
    p = zlib.compress(raw, 9)
    f = foot[:8] + struct.pack('<2I', len(p), zlib.crc32(p)) + foot[16:52]
    return p + f + struct.pack('<I', zlib.crc32(f + bytes(4)))


def bl(at, to, back=True):
    """the Thumb call instruction, or the jump that doesn't come back"""
    o = to - (at + 4)
    if o % 2 or not -(1 << 24) <= o < 1 << 24:
        raise PatchError('too far to call')
    s, i1, i2 = (o >> 24) & 1, (o >> 23) & 1, (o >> 22) & 1
    return struct.pack('<2H', 0xF000 | s << 10 | (o >> 12) & 0x3FF, (0xD000 if back else 0x9000) | (1 ^ i1 ^ s) << 13 | (1 ^ i2 ^ s) << 11 | (o >> 1) & 0x7FF)


def patch(raw, code, start=65, full=80, most=40):
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise PatchError('this is not the 2021-06-15 headset firmware (v1623823641), so nothing was changed')
    if not 40 <= start < full <= 100 or not 1 <= most <= 80:
        raise PatchError('use 40 to 100 degrees with --start below --full, and 1 to 80 percent')
    magic, _, _, _, _, tick, light, command = struct.unpack_from('<I2h2H3I', code)
    if magic != 0x54414548:
        raise PatchError('heat.bin is damaged')
    code = bytearray(code)
    struct.pack_into('<2hH', code, 4, start * 8, full * 8, most)
    out = bytearray(raw)
    for (a, was), to in [(SENSOR, tick)] + [(l, light) for l in LIGHT]:
        if out[a - BASE:a - BASE + 4].hex() != was:
            raise PatchError('unexpected code at 0x%x' % a)
        out[a - BASE:a - BASE + 4] = bl(a, to & ~1)
    a, was = COMMAND
    if out[a - BASE:a - BASE + 12].hex() != was:
        raise PatchError('unexpected code at 0x%x' % a)
    # mov r1, r6; mov r0, r10; pop.w {r4-r10, lr}; b.w ours
    out[a - BASE:a - BASE + 12] = bytes.fromhex('31465046bde8f047') + bl(a + 8, command & ~1, back=False)
    out += code
    if len(out) > ROOM:
        raise PatchError('too big')
    return bytes(out)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('valve'), p.add_argument('out')
    p.add_argument('--start', type=int, default=65), p.add_argument('--full', type=int, default=80), p.add_argument('--most', type=int, default=40)
    a = p.parse_args()
    try:
        raw, foot = unpack(open(a.valve, 'rb').read())
        code = open(os.path.join(HERE, '..', 'headset', 'heat.bin'), 'rb').read()
        new = patch(raw, code, a.start, a.full, a.most)
        fw = pack(new, foot)
        if unpack(fw)[0] != new:
            raise PatchError('packing went wrong')
        if os.path.exists(a.out) and os.path.samefile(a.out, a.valve):
            raise PatchError("that would overwrite Valve's file")
        open(a.out, 'wb').write(fw)
    except (PatchError, OSError, zlib.error) as e:
        sys.exit(str(e))
    print('%s: dims from %d C, %d%% less at %d C. %d bytes free.' % (a.out, a.start, a.most, a.full, ROOM - len(new)))


if __name__ == '__main__':
    main()
