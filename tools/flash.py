#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Flash one device; the others can stay plugged in.

    flash.py list                          devices plugged in, and what they are
    flash.py SERIAL FILE_OR_FOLDER...      flash that device and no other

Give the .fw files, or folders with them: the files for the device are picked by name, the FPGA's first.
Options: --dry-run   only show what would be done
         --tool EXE  Valve's lighthouse_watchman_update, if SteamVR is not in the usual place

Headsets and anything else Borealis has no firmware for are refused. The device's calibration is saved in
the current folder first. Close SteamVR, and keep the cable in until it says "done"."""
import glob, json, os, re, struct, subprocess, sys, time, zlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # usb.py, next to this
from usb import PID, VID, Tracker, TrackerError, serials

BOOTLOADER_PID = 0x2301
TOOL = r'C:\Program Files (x86)\Steam\steamapps\common\SteamVR\tools\lighthouse\bin\win32\lighthouse_watchman_update.exe'

# name, the board's name in our files, its FPGA files (Aurora's and the original), and the hardware IDs (from, to).
# Only what is listed is ever flashed. Headsets have the same USB ID as the rest, so the hardware ID decides.
BOARDS = [
    ('Index Controller', 'index_controller', ('aurora-index.fw', 'index_controller_fpga.fw'), (0x11080000, 0x110FFFFF)),
    ('VIVE Tracker (2018)', 'vive_tracker', ('ice40cm_hdk_20181219v2_26.fw',), (0x84020000, 0x840200FF)),
    ('VIVE Tracker 3.0', 'vive_tracker_ver3', ('aurora-vive3.fw',), (0x84020100, 0x840201FF)),
]


NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
say = print  # flasher.py puts its own here


class Stop(Exception):
    pass


def board_of(hwid):
    return next((b for b in BOARDS if b[3][0] <= hwid <= b[3][1]), None)


def read(serial):
    """(hardware ID, firmware version)"""
    with Tracker(serial) as t:
        v = t.version()
    return struct.unpack_from('<I', v, 41)[0], struct.unpack_from('<I', v, 1)[0]


def usb_list(pid):
    if sys.platform.startswith('linux'):
        out = set()
        for d in glob.glob('/sys/bus/usb/devices/*'):
            try:
                v, p, s = (open(os.path.join(d, n)).read().strip() for n in ('idVendor', 'idProduct', 'serial'))
            except OSError:
                continue
            if (int(v, 16), int(p, 16)) == (VID, pid):
                out.add(s)
        return sorted(out)
    import hid
    return sorted({i.get('serial_number') or '?' for i in hid.enumerate(VID, pid)})


def pick_files(board, paths):
    """(target, file) for what was given, the FPGA's first"""
    found = []
    for p in paths:
        if os.path.isdir(p):
            found += [os.path.join(d, f) for d, _, fs in os.walk(p) for f in sorted(fs) if f.endswith('.fw')]
        elif os.path.isfile(p):
            found.append(p)
        else:
            raise Stop('not found: ' + p)
    out = []
    app = re.compile(r'(^|-)%s(_application_v\d+)?\.fw$' % re.escape(board[1]))
    for target, fits in (('ice40', lambda f: f in board[2]), ('application', lambda f: bool(app.search(f)))):
        fs = [f for f in found if fits(os.path.basename(f))]
        if len(fs) > 1:
            raise Stop('more than one %s file for it: %s' % (target, ', '.join(fs)))
        out += [(target, f) for f in fs]
    used = [f for _, f in out]
    for p in paths:
        if os.path.isfile(p) and p not in used:
            raise Stop('%s is not for the %s' % (p, board[0]))
    if not out:
        raise Stop('no firmware for the %s in there' % board[0])
    return out


def steamvr_running():
    if os.name != 'nt':
        return not subprocess.run(['pgrep', '-x', 'vrserver'], capture_output=True).returncode
    r = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq vrserver.exe'], capture_output=True, text=True, creationflags=NO_WINDOW)
    return 'vrserver.exe' in r.stdout


def wait_for(serial, pid, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if serial in usb_list(pid):
            return
        time.sleep(.3)
    raise Stop('%s did not come back; unplug it, plug it in and try again' % serial)


def save_calibration(serial, folder='.'):
    """as it is, for settings.py restore, and readable"""
    with Tracker(serial) as t:
        raw = t.settings_read()
    try:
        text = zlib.decompress(raw)
        fits = json.loads(text).get('device_serial_number') == serial
    except (ValueError, AttributeError, zlib.error):
        fits = False
    if not fits:
        raise Stop('could not read the calibration, so nothing was flashed')
    name = os.path.abspath(os.path.join(folder, '%s-config-%s' % (serial, time.strftime('%Y%m%d-%H%M%S'))))
    for path, data in ((name, raw), (name + '.json', text)):
        with open(path, 'xb') as f:
            f.write(data)
    say('calibration saved: ' + name)


def flash(serial, hwid, target, path, tool, resume=False):
    """resume: an update was interrupted, so the device is in its bootloader already"""
    others = usb_list(BOOTLOADER_PID)
    if others and not (resume and others == [serial]):
        raise Stop('already in the bootloader: %s. Unplug it first' % ', '.join(others))
    say('flashing %s with %s' % (target, os.path.basename(path)))
    if not others:
        with Tracker(serial) as t:
            t.restart(bootloader=True)
    wait_for(serial, BOOTLOADER_PID, 20)
    if usb_list(BOOTLOADER_PID) != [serial]:
        raise Stop('another device went into the bootloader too; nothing was written')
    time.sleep(1)
    r = subprocess.run([tool, '-s', serial, '-mw3', '--hwid', '%08x' % hwid, '--via-bootloader', '--force-update',
                        '--target=' + target, path], capture_output=True, timeout=180, creationflags=NO_WINDOW)
    text = (r.stdout + r.stderr).decode('latin1')
    if 'uccessfully updated' not in text:
        say(re.sub(r'\.{10,}', '...', text).strip()[-1500:])
        raise Stop(target + ' was not confirmed')
    wait_for(serial, PID, 30)
    time.sleep(3)


def main(argv):
    tool, dry = TOOL, '--dry-run' in argv
    argv = [a for a in argv if a != '--dry-run']
    if '--tool' in argv[:-1]:
        i = argv.index('--tool')
        tool, argv = argv[i + 1], argv[:i] + argv[i + 2:]
    try:
        if argv == ['list']:
            for s in serials():
                hwid, fw = read(s)
                b = board_of(hwid)
                print('%s  %-22s hardware ID 0x%08x, firmware %s' % (s, b[0] if b else 'not supported', hwid,
                      time.strftime('%Y-%m-%d', time.gmtime(fw))))
            return 0
        if len(argv) < 2 or argv[0].startswith('-'):
            print(__doc__)
            return 1
        serial, paths = argv[0], argv[1:]
        if serial not in serials():
            raise Stop('%s is not plugged in' % serial)
        hwid, _ = read(serial)
        board = board_of(hwid)
        if not board:
            raise Stop('%s has hardware ID 0x%08x, which is not a supported device' % (serial, hwid))
        files = pick_files(board, paths)
        print(serial, 'is a', board[0])
        for target, path in files:
            print('  %-12s %s' % (target, path))
        if dry:
            return 0
        if steamvr_running():
            raise Stop('close SteamVR first')
        if not os.path.isfile(tool):
            raise Stop("Valve's update tool is not at " + tool)
        save_calibration(serial)
        for target, path in files:
            flash(serial, hwid, target, path, tool)
        print('done:', serial)
        return 0
    except (Stop, TrackerError) as e:
        print('stopped:', e, file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
