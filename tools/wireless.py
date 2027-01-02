#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Authors:
#	Nyabsi <nyabsi@sovellus.cc>

"""Reads a device through its receiver, without a cable. Switch the device on and close SteamVR first.

    wireless.py list                     the receivers, and which device answers on each
    wireless.py stats [RECEIVER]         battery, versions and tasks of every device that answers (or of one)
    wireless.py log [RECEIVER]           the kept text log
    wireless.py events [RECEIVER]        the event log

It only reads: of the console commands it types none but those in READS."""
import os, re, struct, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # usb.py, next to this
from usb import TrackerError, Wireless, describe_event, receivers

READS = ('info', 'battery', 'tasks')
WAIT = 20  # tries, about half a second, for a receiver without a device


def steamvr_running():
    if os.name == 'nt':
        t = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True, errors='replace').stdout
        return 'vrserver.exe' in t.lower()
    return subprocess.run(['pgrep', '-x', 'vrserver'], capture_output=True).returncode == 0


def ask(t, line):
    if line not in READS:
        raise TrackerError('%r is not one of the reading commands' % line)
    return t.command(line, 1.0).strip()


def version(t):
    """(firmware build, hardware ID) of the device, or None if none answers."""
    try:
        v = t.get(0x05, WAIT)
    except TrackerError:
        return None
    fw, = struct.unpack_from('<I', v, 1)
    hwid, = struct.unpack_from('<I', v, 41)
    return (fw, hwid) if fw else None


def main(argv):
    what = argv[0] if argv else 'list'
    if what not in ('list', 'stats', 'log', 'events') or len(argv) > 2:
        print(__doc__)
        return 1
    try:
        if steamvr_running():
            raise TrackerError('SteamVR is running: close it first, as it asks the receivers too')
        found = receivers()
        if argv[1:]:
            if argv[1] not in found:
                raise TrackerError('no receiver %s: there are %s' % (argv[1], ', '.join(found) or 'none'))
            found = argv[1:]
        answered = 0
        for s in found:
            try:
                with Wireless(s) as t:
                    v = version(t)
                    if not v:
                        print('%s  no device answers' % s)
                        continue
                    answered += 1
                    print('%s  hardware ID 0x%08x, firmware 0x%08x (%s)' % (
                        s, v[1], v[0], time.strftime('%Y-%m-%d %H:%M', time.gmtime(v[0]))))
                    if what == 'stats':
                        for c in READS:
                            print('--- %s\n%s' % (c, ask(t, c)))
                    elif what == 'log':
                        print(t.text(True))
                    elif what == 'events':
                        for k, r in t.events():
                            print(describe_event(k, r))
            except (TrackerError, OSError) as e:
                print('%s  %s' % (s, e))
        return 0 if answered else 1
    except TrackerError as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
