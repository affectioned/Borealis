#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Keep the Valve Index headset's own log, which holds only its last 8 KB. Works with Valve's firmware.

    headset_log.py [--dir FOLDER] run      save new lines until stopped (Ctrl+C), also while SteamVR runs
    headset_log.py [--dir FOLDER] report   what went wrong so far

It only reads: nothing is flashed, no setting is changed and no command is sent. The DisplayPort error counts
come from SteamVR's log, which has them for each start of SteamVR."""
import collections, glob, os, re, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # usb.py, next to this
from usb import Tracker, TrackerError, serials

HEADSETS = (0x2213, 0x2214, 0x2215)  # the upper half of the hardware ID
EVERY_S = 10
STEAMVR_LOGS = r'C:\Program Files (x86)\Steam\logs'

# what a line means -> how to find it. Going to standby always logs a few failed reads, see routine().
PROBLEMS = [
    ('crash or restart', r'ASSERT FAILED|\*\*\* \w+ fault|Reset reason|Application Version'),
    ('video reset', r'full hpd reset|Resetting Video|reset_required|failed panel power|\[panel\].*err|bl failed'),
    ('video link', r'\[ANX\].*(Fail|Error)|MIPI Read timeout|backlight.*(fail|switch)|lp8556_enable fail'),
    ('audio', r'\[audio\] (glitch|fault|bad state|power on failed|message queue full)|i2s data lost'),
    ('motion sensor', r'IMU: SPI transfer failed'),
    ('tracking chip', r'FPGA: config fail|cfg fail|unzip error'),
    ('internal bus', r'twi_manager\w* .*(Failed|failure)|SPI: transfer timeout'),
    ('temperature', r'temp\(C\)'),
]
LINE = re.compile(r'(?:^|(?<=\s))(\d+):(\d\d):(\d\d)\.(\d{3}) ')


def uptime(line):
    m = LINE.match(line)
    return m and int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3]) + int(m[4]) / 1000


def problems(lines):
    """(kind, line), without what every switch to standby logs: the audio chips lose the video clock"""
    standby = None
    for l in lines:
        t = uptime(l)
        if 'Video state: stable -> standby' in l:
            standby = t
        for kind, what in PROBLEMS:
            if not re.search(what, l):
                continue
            routine = standby is not None and t is not None and 0 <= t - standby < 60 and \
                re.search(r'i2s data lost|twi_manager_read Failed', l)
            if not routine:
                yield kind, l
            break


def lanes(text):
    """[(time, [errors or None for each of the 4 lanes])] from vrcompositor.txt"""
    out = []
    for l in text.splitlines():
        m = re.match(r'(.*?) \[Info\] - DisplayPort_LinkInfo \[0x0210\] = ((?:0x\w\w ?){8})', l)
        if not m:
            continue
        v = struct.unpack('<4H', bytes(int(x, 16) for x in m[2].split()))
        out.append((m[1], [None if x == 0xFFFF or not x >> 15 else x & 0x7FFF for x in v]))
    return out


def find_headset():
    for s in serials(wait=False):
        try:
            with Tracker(s) as t:
                hwid, = struct.unpack_from('<I', t.version(), 41)
        except (TrackerError, OSError):
            continue
        if hwid >> 16 in HEADSETS:
            return s
    return None


def read_text(path):
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            return f.read()
    except OSError:
        return ''


class Keeper:
    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.part = ''    # of a line that isn't finished yet
        self.recent = collections.deque(maxlen=600)
        for l in self.lines()[-600:]:
            self.recent.append(l)

    def lines(self):
        return [l.split(' | ', 1)[1] for p in sorted(glob.glob(os.path.join(self.folder, 'headset-*.log')))
                for l in read_text(p).splitlines() if ' | ' in l]

    def write(self, name, rows):
        if rows:
            with open(os.path.join(self.folder, name), 'a', encoding='utf-8', newline='\n') as f:
                f.write(''.join(r + '\n' for r in rows))

    def add(self, text, old=False):
        """saves the finished lines; old: read from the start, so some may be saved already. Returns the new ones"""
        whole = ('' if old else self.part) + text
        *done, self.part = whole.split('\n')
        done = [l.rstrip() for l in done if l.strip()]
        if old:
            if done and not uptime(done[0]):
                done = done[1:]   # cut off in the middle
            seen = set(self.recent)
            done = [l for l in done if l not in seen]
        now = time.strftime('%Y-%m-%d %H:%M:%S')
        self.write(time.strftime('headset-%Y-%m.log'), ['%s%s | %s' % (now, ' earlier' if old else '', l) for l in done])
        self.recent.extend(done)
        return done

    def add_lanes(self, logs):
        known = set(read_text(os.path.join(self.folder, 'displayport.tsv')).splitlines())
        rows = []
        for p in ('vrcompositor.previous.txt', 'vrcompositor.txt'):
            for when, v in lanes(read_text(os.path.join(logs, p))):
                row = when + '\t' + '\t'.join('-' if x is None else str(x) for x in v)
                if row not in known:
                    known.add(row)
                    rows.append(row)
        self.write('displayport.tsv', rows)
        return rows


def run(keeper, logs, say=print, rounds=None, sleep=time.sleep):
    missing = False
    while rounds is None or rounds > 0:
        serial = find_headset()
        if not serial:
            if not missing:
                say(time.strftime('%H:%M:%S'), 'no Index headset found, waiting for it')
            missing = True
            sleep(EVERY_S)
            rounds = rounds and rounds - 1
            continue
        missing = False
        try:
            with Tracker(serial) as t:
                new = keeper.add(t.text(True), old=True)
                say(time.strftime('%H:%M:%S'), 'reading the headset,', len(new), 'lines from before')
                while rounds is None or rounds > 0:
                    rounds = rounds and rounds - 1
                    for kind, l in problems(keeper.add(t.text())):
                        say(time.strftime('%H:%M:%S'), kind + ':', l)
                    for row in keeper.add_lanes(logs):
                        say(time.strftime('%H:%M:%S'), 'DisplayPort errors per lane:', row.replace('\t', ' '))
                    sleep(EVERY_S)
        except (TrackerError, OSError) as e:
            say(time.strftime('%H:%M:%S'), 'lost the headset:', e)
            sleep(EVERY_S)


def report(keeper):
    found = collections.defaultdict(list)
    lines = keeper.lines()
    for kind, l in problems(lines):
        found[kind].append(l)
    print(len(lines), 'lines saved,', sum(map(len, found.values())), 'of them worth a look')
    for kind, ls in sorted(found.items(), key=lambda x: -len(x[1])):
        print('\n%s: %d' % (kind, len(ls)))
        for l in ls[-5:]:
            print('   ', l[:160])
    rows = read_text(os.path.join(keeper.folder, 'displayport.tsv')).splitlines()
    if rows:
        print('\nDisplayPort errors when SteamVR started (lanes 1 to 4, - is not read):')
        for r in rows[-12:]:
            print('   ', r.replace('\t', '  '))


def main(argv):
    folder, logs = 'headset-log', STEAMVR_LOGS
    for name in ('--dir', '--steamvr-logs'):
        if name in argv[:-1]:
            i = argv.index(name)
            value, argv = argv[i + 1], argv[:i] + argv[i + 2:]
            folder, logs = (value, logs) if name == '--dir' else (folder, value)
    if argv not in (['run'], ['report']):
        print(__doc__)
        return 1
    sys.stdout.reconfigure(errors='replace')
    keeper = Keeper(folder)
    try:
        report(keeper) if argv == ['report'] else run(keeper, logs, lambda *a: print(*a, flush=True))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
