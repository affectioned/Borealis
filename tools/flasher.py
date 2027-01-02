#!/usr/bin/env python3
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""A window for flash.py: pick a device, press a button. For Windows and Linux.

Downloads the firmware itself, saves the device's calibration, and can finish an update that was interrupted.

    flasher.py [--build FILE_OR_FOLDER]   install this build of Borealis instead of the released one"""
import glob, json, os, queue, re, sys, threading, time, tkinter as tk
import customtkinter as ctk
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flash as F
import firmware_sources as S
from usb import TrackerError, serials

BLACK, LINE, TEXT, DIM, FAINT, WARN = '#000000', '#262626', '#f4f4f4', '#8e8e8e', '#555555', '#e5b454'
WINDOWS = os.name == 'nt'
FONT = 'Segoe UI' if WINDOWS else 'Noto Sans'
TRIED = {'vive_tracker': '', 'index_controller': '', 'vive_tracker_ver3': 'We have not tried this model ourselves.'}
NAMES = {'vive_tracker': 'VIVE Tracker 2.0', 'vive_tracker_ver3': 'VIVE Tracker 3.0', 'index_controller': 'Index Controller'}
FIRST_BOREALIS = 1767225600  # firmware dates from 2026 on are Borealis; the originals are older


def home():
    base = os.environ.get('LOCALAPPDATA') if WINDOWS else os.environ.get('XDG_DATA_HOME')
    d = os.path.join(base or os.path.expanduser('~/AppData/Local' if WINDOWS else '~/.local/share'), 'Borealis Flasher' if WINDOWS else 'borealis-flasher')
    os.makedirs(d, exist_ok=True)
    return d


def find_tool():
    """Valve's update program, in whichever Steam library SteamVR is"""
    if WINDOWS:
        roots, last = [r'C:\Program Files (x86)\Steam'], 'win32/lighthouse_watchman_update.exe'
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
                roots.insert(0, winreg.QueryValueEx(k, 'SteamPath')[0])
        except OSError:
            pass
    else:
        roots, last = [os.path.expanduser(p) for p in ('~/.local/share/Steam', '~/.steam/steam', '~/.var/app/com.valvesoftware.Steam/.local/share/Steam')], 'linux64/lighthouse_watchman_update'
    for r in list(roots):
        try:
            with open(os.path.join(r, 'steamapps', 'libraryfolders.vdf'), encoding='utf-8', errors='replace') as f:
                roots += [p.replace('\\\\', '\\') for p in re.findall(r'"path"\s+"([^"]+)"', f.read())]
        except OSError:
            pass
    for r in roots:
        p = os.path.normpath(os.path.join(r, 'steamapps/common/SteamVR/tools/lighthouse/bin', last))
        if os.path.isfile(p):
            return p
    return None


class Device:
    def __init__(self, serial, hwid, version, stuck=False):
        self.serial, self.hwid, self.version, self.stuck = serial, hwid, version, stuck
        b = F.board_of(hwid) if hwid is not None else None
        self.board = b[1] if b else None

    @property
    def name(self):
        return NAMES.get(self.board, 'Unknown device')

    @property
    def state(self):
        if self.stuck:
            return 'An update was interrupted'
        made = time.strftime('%Y-%m-%d', time.gmtime(self.version))
        return ('Borealis, ' if self.version >= FIRST_BOREALIS else 'Original firmware, ') + made


class Work:
    """everything that isn't the window, so it can be tested without one"""

    def __init__(self, folder, build=None):
        self.folder, self.known, self.build = folder, {}, build
        self.notes = os.path.join(folder, 'unfinished.json')

    def unfinished(self):
        try:
            with open(self.notes, encoding='utf-8') as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def note(self, serial, entry):
        d = self.unfinished()
        d.pop(serial, None)
        if entry:
            d[serial] = entry
        with open(self.notes + '.new', 'w', encoding='utf-8') as f:
            json.dump(d, f)
        os.replace(self.notes + '.new', self.notes)

    def look(self):
        """(problem or None, devices)"""
        if not find_tool():
            return 'Install SteamVR first. Its update program does the flashing.', []
        if F.steamvr_running():
            return 'Close SteamVR first.', []
        here = serials(wait=False)
        self.known = {s: d for s, d in self.known.items() if s in here}
        for s in here:
            if s not in self.known:
                try:
                    self.known[s] = Device(s, *F.read(s))
                except (TrackerError, OSError):
                    # still starting, or busy: the next look gets it. On Linux it can also be the udev rules
                    if not WINDOWS and not any(os.access(h, os.W_OK) for h in glob.glob('/dev/hidraw*')):
                        return 'This user may not use the device yet. Install the steam-devices package, then plug it in again.', []
        out = [d for d in self.known.values() if d.board]
        old = self.unfinished()
        for s in F.usb_list(F.BOOTLOADER_PID):
            out.append(Device(s, old.get(s, {}).get('hwid'), 0, stuck=True))
        return None, sorted(out, key=lambda d: d.serial)

    @staticmethod
    def steps(device):
        parts = ['Update the tracking chip', 'Update the main firmware']
        if device.stuck:
            parts.reverse()  # it only leaves the bootloader with a whole application, so that one goes first
        return ['Get the firmware'] + ([] if device.stuck else ['Save the calibration']) + parts

    def run(self, device, what, say, step=lambda i: None):
        """flashes it; raises Stop, TrackerError or SourceError with something to read"""
        F.say = say
        s = device.serial
        step(0)
        files = S.get(device.board, what, os.path.join(self.folder, 'firmware'))
        if self.build and what == 'borealis':
            ours = [f for f in F.pick_files(F.board_of(device.hwid), [self.build]) if f[0] == 'application']
            if not ours:
                raise F.Stop('no Borealis for the %s in %s' % (device.name, self.build))
            files = [f for f in files if f[0] != 'application'] + ours
        if F.steamvr_running():
            raise F.Stop('SteamVR was opened. Close it and try again.')
        tool = find_tool()
        if not tool:
            raise F.Stop('SteamVR is not installed.')
        if not device.stuck:
            if F.read(s)[0] != device.hwid:
                raise F.Stop('The device changed. Unplug it, plug it in and try again.')
            step(1)
            keep = os.path.join(self.folder, 'calibration')
            os.makedirs(keep, exist_ok=True)
            F.save_calibration(s, keep)
        if device.stuck:
            files.reverse()  # as in steps()
        self.note(s, {'hwid': device.hwid, 'what': what})
        for i, (target, path) in enumerate(files):
            step(len(self.steps(device)) - len(files) + i)
            F.flash(s, device.hwid, target, path, tool, resume=device.stuck and i == 0)
        new = F.read(s)
        if new[0] != device.hwid or (new[1] >= FIRST_BOREALIS) != (what == 'borealis'):
            raise F.Stop('It finished, but the device does not report the new firmware. Try again.')
        self.note(s, None)
        self.known.pop(s, None)


class Window:
    def __init__(self, work):
        self.work, self.q, self.busy, self.ask, self.shown = work, queue.Queue(), False, None, None
        self.seen = None
        ctk.set_appearance_mode('dark')
        r = self.root = ctk.CTk(fg_color=BLACK)
        r.title('Borealis Flasher')
        r.geometry('660x600')
        r.minsize(600, 520)
        r.protocol('WM_DELETE_WINDOW', self.close)
        here = os.path.dirname(os.path.abspath(__file__))
        try:
            if WINDOWS:
                r.iconbitmap(os.path.join(here, 'flasher.ico'))
            else:
                self.icon = tk.PhotoImage(file=os.path.join(here, 'flasher.png'))
                r.iconphoto(True, self.icon)
        except tk.TclError:
            pass
        self.text(r, 'Borealis Flasher', 26, TEXT, True).pack(anchor='w', padx=32, pady=(26, 0))
        self.text(r, 'Test build: ' + os.path.basename(os.path.normpath(work.build)) if work.build else 'Open firmware for longer battery life', 13, WARN if work.build else DIM).pack(anchor='w', padx=32, pady=(2, 18))
        self.text(r, 'Borealis and Aurora are made by Nyabsi. Unofficial, not by HTC or Valve.', 11, FAINT).pack(side='bottom', anchor='w', padx=32, pady=(8, 18))
        self.body = ctk.CTkFrame(r, fg_color=BLACK)
        self.body.pack(fill='both', expand=True, padx=32)
        self.message('Looking for devices', '')
        threading.Thread(target=self.watch, daemon=True).start()
        r.after(100, self.pump)

    def text(self, parent, t, size, color, bold=False, wrap=540):
        return ctk.CTkLabel(parent, text=t, text_color=color, font=(FONT, size, 'bold') if bold else (FONT, size),
                            justify='left', anchor='w', wraplength=wrap, fg_color='transparent', height=0)

    def button(self, parent, t, do, main=False):
        return ctk.CTkButton(parent, text=t, command=do, font=(FONT, 13, 'bold') if main else (FONT, 13), corner_radius=18, height=36, width=0, cursor='hand2',
                             fg_color=TEXT if main else BLACK, hover_color='#cccccc' if main else '#181818', text_color=BLACK if main else TEXT,
                             border_width=0 if main else 1, border_color='#3a3a3a')

    def card(self, fill=True):
        c = ctk.CTkFrame(self.body, fg_color=BLACK, border_width=1, border_color=LINE, corner_radius=16)
        c.pack(fill='x' if fill else None, pady=(0, 12))
        inner = ctk.CTkFrame(c, fg_color=BLACK)
        inner.pack(fill='both', expand=True, padx=20, pady=16)
        return inner

    def watch(self):
        while True:
            if not self.busy:
                try:
                    found = self.work.look()
                except ImportError:
                    found = ('The hidapi package is missing: python -m pip install hidapi', [])
                except Exception as e:  # keep looking, whatever one look ran into
                    found = ('Could not look for devices: %s' % e, [])
                self.q.put(('found', found))
            time.sleep(1.5)

    def pump(self):
        try:
            while True:
                kind, v = self.q.get_nowait()
                if kind == 'found' and not self.busy:
                    self.seen = v
                    if not self.ask:
                        self.home()
                elif kind == 'step':
                    self.mark(v)
                elif kind == 'end':
                    self.busy = False
                    self.result(*v)
        except queue.Empty:
            pass
        self.root.after(100, self.pump)

    def clear(self):
        for w in self.body.winfo_children():
            w.destroy()

    def message(self, head, more):
        c = self.card()
        self.text(c, head, 16, TEXT, True).pack(anchor='w')
        if more:
            self.text(c, more, 13, DIM).pack(anchor='w', pady=(6, 0))
        return c

    def home(self):
        problem, devices = self.seen or (None, [])
        now = (problem, [(d.serial, d.state, d.board) for d in devices])
        if now == self.shown:
            return
        self.shown = now
        self.clear()
        if problem:
            self.message(problem, '')
        elif not devices:
            self.message('Plug in your tracker or controller', 'Use its USB cable, and one that carries data, not only power. '
                         'Turn the device on if nothing shows up.\n\nWorks with the VIVE Tracker 2.0 and 3.0 and the Index Controller.')
        for d in devices:
            c = self.card()
            left = ctk.CTkFrame(c, fg_color=BLACK)
            left.pack(side='left')
            self.text(left, d.name, 16, TEXT, True).pack(anchor='w')
            self.text(left, d.serial, 12, DIM).pack(anchor='w', pady=(2, 0))
            self.text(left, d.state, 12, WARN if d.stuck else DIM).pack(anchor='w', pady=(2, 0))
            if not d.board:
                self.text(c, 'Unplug it, wait a few seconds\nand plug it in again.', 12, DIM).pack(side='right')
                continue
            if d.stuck:
                what = self.work.unfinished()[d.serial]['what']
                self.button(c, 'Finish it', lambda d=d, w=what: self.confirm(d, w), True).pack(side='right')
                continue
            on = d.version >= FIRST_BOREALIS
            self.button(c, 'Install again' if on else 'Install Borealis', lambda d=d: self.confirm(d, 'borealis'), not on).pack(side='right')
            if on and 'original' in S.SETS[d.board]:
                self.button(c, 'Restore original', lambda d=d: self.confirm(d, 'original')).pack(side='right', padx=8)

    def confirm(self, d, what):
        self.ask = d
        self.clear()
        c = self.message(('Install Borealis on this %s?' if what == 'borealis' else 'Put the original firmware back on this %s?') % d.name, d.serial)
        lines = ['Keep the cable in until it says it is done.', 'Keep SteamVR closed.']
        if not d.stuck:
            lines.append('The calibration is saved first.')
        if what == 'borealis':
            lines.append('This is not firmware from the maker, and it may affect your warranty.')
            if 'original' not in S.SETS[d.board]:
                lines.append('This app cannot put the original firmware back on this model yet.')
            if TRIED[d.board]:
                lines.append(TRIED[d.board])
        for i, l in enumerate(lines):
            self.text(c, '\u2022  ' + l, 13, TEXT).pack(anchor='w', pady=(14 if i == 0 else 4, 0))
        row = ctk.CTkFrame(c, fg_color=BLACK)
        row.pack(anchor='w', pady=(22, 2))
        self.button(row, 'Install' if what == 'borealis' else 'Restore', lambda: self.start(d, what), True).pack(side='left')
        self.button(row, 'Cancel', self.back).pack(side='left', padx=8)

    def back(self):
        self.ask = self.shown = None
        self.clear()
        self.home()

    def start(self, d, what):
        self.busy = True
        self.clear()
        c = self.message('Working on your ' + d.name, 'Keep the cable in. It disconnects and reconnects by itself, and takes a few minutes.')
        self.bar = ctk.CTkProgressBar(c, height=4, corner_radius=2, fg_color=LINE, progress_color=TEXT, mode='indeterminate', indeterminate_speed=.7)
        self.bar.pack(fill='x', pady=(18, 14))
        self.bar.start()
        self.rows = []
        for t in self.work.steps(d):
            row = ctk.CTkFrame(c, fg_color=BLACK)
            row.pack(anchor='w', pady=3)
            dot = self.text(row, '\u25cb', 14, FAINT)
            dot.configure(width=24)
            dot.pack(side='left')
            name = self.text(row, t, 13, FAINT)
            name.pack(side='left')
            self.rows.append((dot, name))
        self.hint = self.text(c, '', 12, WARN)
        self.hint.pack(anchor='w', pady=(8, 0))
        self.mark(0)

        def go():
            log = os.path.join(self.work.folder, 'log.txt')

            def say(t):
                with open(log, 'a', encoding='utf-8') as f:
                    f.write('%s %s %s\n' % (time.strftime('%Y-%m-%d %H:%M:%S'), d.serial, t))
            try:
                self.work.run(d, what, say, lambda i: self.q.put(('step', i)))
                say('done: ' + what)
                self.q.put(('end', (d, what, None)))
            except (F.Stop, TrackerError, S.SourceError) as e:
                say('stopped: %s' % e)
                self.q.put(('end', (d, what, str(e))))
            except Exception as e:
                say('stopped: %r' % e)
                self.q.put(('end', (d, what, 'something went wrong: %s' % e)))
        threading.Thread(target=go, daemon=True).start()

    def mark(self, now):
        for i, (dot, name) in enumerate(self.rows):
            dot.configure(text='\u2713' if i < now else '\u25cf' if i == now else '\u25cb', text_color=TEXT if i <= now else FAINT)
            name.configure(text_color=DIM if i < now else TEXT if i == now else FAINT)

    def result(self, d, what, error):
        self.bar.stop()
        self.clear()
        self.ask = d
        if error:
            c = self.message('It stopped', error[:1].upper() + error[1:])
            self.text(c, 'If the device no longer turns on, leave it plugged in. It shows up as interrupted, and you can finish it.', 13, DIM).pack(anchor='w', pady=(10, 0))
        else:
            c = self.message('\u2713  Done', ('Your %s runs Borealis now.' if what == 'borealis' else 'Your %s has its original firmware again.') % d.name
                             + ' Its pairing and calibration are kept. You can unplug it.')
        self.button(c, 'Back', self.back, True).pack(anchor='w', pady=(20, 2))

    def close(self):
        if self.busy:
            self.hint.configure(text='Wait until it is done before closing this window.')
        else:
            self.root.destroy()


def main():
    a = sys.argv[1:]
    if a and (len(a) != 2 or a[0] != '--build' or not os.path.exists(a[1])):
        sys.exit(__doc__)
    Window(Work(home(), os.path.abspath(a[1]) if a else None)).root.mainloop()


if __name__ == '__main__':
    main()
