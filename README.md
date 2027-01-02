# Borealis (unofficial fork)

This is an unofficial fork of [Borealis](https://github.com/Nyabsi/Borealis) by Nyabsi, who wrote the firmware. All credit for it goes there. It follows the original and adds a few changes of our own.

## What's different here?

| Change | Status |
| --- | --- |
| A tracker on a weak USB port or hub asks for less power when the port keeps cutting out, instead of retrying 500 mA forever | Tested on one VIVE Tracker 2.0, on a USB port that kept cutting out: from 5 power losses in 30 seconds to none in 45. It then gets just enough to hold its charge while it is on |
| An Index Controller no longer switches off because its battery voltage dips for a moment | Simulated only, **not tested on a controller yet** |
| [Borealis Flasher](#borealis-flasher), an app to install Borealis with a button | Used on Windows to install this fork's build on a VIVE Tracker 2.0. Restoring and finishing an interrupted update are tested with pretend devices only |
| [Flash one device](#flashing-one-device-without-unplugging-the-others) while the others stay plugged in | Used once, on an Index Controller next to a plugged-in Index headset |
| [Heat control for the Index headset](#heat-control-for-the-index-headset), added to Valve's firmware | Runs on one headset. Dimming, and how much it helps, is not tested in VR yet |
| A table of [which FPGA file](#which-fpga-file) each device needs | The VIVE Tracker (2018) file was flashed to three trackers and the power saving turned on; tracking is not tested yet |

## Why isn't this in the original?

We haven't sent these changes to the original project. Its [contribution rules](https://github.com/Nyabsi/Borealis/blob/master/CONTRIBUTING.md) ask for pull request descriptions written without AI, and for a public email address on every commit. We write our code and text with the help of AI and prefer to stay anonymous, so we keep our changes here. That's the project's choice to make, and we respect it.

The changes are under the same licence, so anyone may take them, the original project included.

Please report problems with this fork here, not to the original project.

---

# About Borealis

> [!TIP]
> Please consider [buying me a coffee](https://ko-fi.com/nyabsi). These things, they take time.

An open source application firmware for Atmel ATSAMG55 Processor.

> Thanks, Valve <3

> [!CAUTION]
> Never flash pre-built firmware from unknown sources. Malicious firmware could make your device act as a USB keyboard or other input device (like a [Rubber Ducky](https://shop.hak5.org/products/usb-rubber-ducky)) and compromise your computer or data.

> [!NOTE]
> Borealis has sister project, Aurora. It is required for some features, including power saving. You need to download Aurora from [here](https://github.com/Nyabsi/Aurora/releases/tag/1.0.0) to use all of Borealis's functionality.

## Wiki
 
Look at the [Borealis Wiki](https://github.com/Nyabsi/Borealis/wiki) for further information about flashing and building the project.

## What does it do?

- Fixes awful behaviour on Tundras such as turning on while charging.
- Improves battery life up to ~2x more, under ideal conditions!
- Liberates your closed source firmware, allowing for hardware modifications :>
- Adds new swag charging indicator, makes it more obvious that your devices is charging :o

## Supported devices

> [!CAUTION]
> Only the devices marked as tested are guaranteed to work. Other devices are not, devices specifically not mentioned in the list i.e., Vive Tracker (1.0) or Vive Controller (1.0) are **NOT** supported and will not work.

| Product | Maker | Type | Tested |
| --- | --- | --- | :---: |
| Tundra Tracker | Tundra Labs | Tracker | ✅ |
| VIVE Tracker (2018) | HTC | Tracker | ✅ |
| VIVE Tracker 3.0 | HTC | Tracker | ✅ |
| eteeTracker SteamVR | TG0 | Tracker | ✅ |
| VIVE Controller (2018) | HTC | Controller | ✅ |
| Index Controller | Valve | Controller | ✅ |

## Borealis Flasher

An app for Windows and Linux that installs Borealis without a command line, for the VIVE Tracker 2.0 (2018), the VIVE Tracker 3.0 and the Index Controller.

![Borealis Flasher with three trackers](docs/flasher.png)

1. Install SteamVR, and close it. Its update program does the flashing.
2. Start Borealis Flasher and plug in the device with a USB cable that carries data.
3. Press *Install Borealis* and keep the cable in until it says it is done.

It installs the original Borealis 1.0.0 and Aurora 1.0.0, downloaded from their own release pages and checked before use. It saves the calibration first, leaves headsets and other devices alone, and can finish an update that was interrupted. *Restore original* puts the maker's firmware back on a VIVE Tracker 2.0 or Index Controller, not on a 3.0 yet.

Windows may warn that the app is from an unknown publisher, because it isn't signed. On Linux, the `steam-devices` package is needed, and nobody has flashed a device from there with it yet.

From source: `python -m pip install hidapi customtkinter`, then `python tools/flasher.py`.

## Flashing one device without unplugging the others

`tools/flash.py` flashes the device whose serial number you give it, and no other. It picks the right files for that device, saves its calibration first, and refuses headsets and files made for something else. It needs Windows, SteamVR (installed, but closed) and `python -m pip install hidapi`.

```
python tools/flash.py list
python tools/flash.py LHR-XXXXXXXX path/to/aurora path/to/borealis
```

Used once on a real Index Controller, for the application only. It knows the Index Controller, the VIVE Tracker (2018) and the VIVE Tracker 3.0.

## Keeping the Index headset's log

The Valve Index headset logs its video link, panels, audio and crashes, but only keeps the last 8 KB. `tools/headset_log.py run` saves new lines as they come, and `tools/headset_log.py report` lists what went wrong, with the DisplayPort errors SteamVR found at each start. It only reads, and works with Valve's firmware. Not tested while SteamVR runs yet.

## Heat control for the Index headset

**Experimental: one headset runs this, and it hasn't been tested in VR yet.** On that headset, putting Valve's firmware back worked, and three crashes in a row put it in recovery mode, where it can be flashed again.

The Index headset measures the temperature at its display chip every 5 seconds, but Valve's firmware only records it. `tools/patch_headset.py` adds a small piece of code to your own copy of Valve's firmware (the 2021-06-15 version that SteamVR installs). Above 65 °C the screens dim one percent at a time, to 40 % less at 80 °C, and come back as it cools. It can only lower the brightness, and if the sensor fails, brightness goes back to normal. The limits can be changed.

    python tools/patch_headset.py VALVE.fw headset-heat.fw --start 65 --full 80 --most 40

The limits can also be changed while you wear it, through the headset's USB console: `heat` shows the state, `heat off` and `heat auto` turn it off and on, `heat fixed 30` dims by 30 % at once, and `heat set 65 80 40` sets start, full and most. They last until the headset loses power. It also logs its temperature once a minute. These commands have only run in the emulator so far.

It writes a new file and doesn't touch the headset. `headset/test_heat.py` runs Valve's backlight code in an emulator, stock and patched, and checks that a dimmed headset sets its backlight exactly as Valve's firmware does at that lower brightness.

## Which FPGA file?

The Aurora download has a file for each of these devices. Flash it as `ice40`, as described in [Installing](https://github.com/Nyabsi/Borealis/wiki/Installing).

| Product | File |
| --- | --- |
| Tundra Tracker | `aurora-tundra.fw` |
| VIVE Tracker (2018) | `ice40cm_hdk_20181219v2_26.fw` |
| VIVE Tracker 3.0 | `aurora-vive3.fw` |
| Index Controller | `aurora-index.fw` |

The VIVE Tracker (2018) needs the unpatched file: its light sensors (TS4231) can already sleep with it, and Borealis leaves the power saving off if the design is a patched one. The design it ships with, 2.19, is too old for that.

## License

This software is licensed under the Mozilla Public License 2.0 (MPL-2.0), see [LICENSE](LICENSE) for more details.

## Disclaimer
 
Borealis is an independent project and is not affiliated with, endorsed by or sponsored by Valve Corporation, HTC Corporation, Tundra Labs or any other company referenced in this document. It does not incorporate any source code or intellectual property belonging to these companies. All product names, trademarks and registered trademarks are the property of their respective owners and are used for identification purposes only.
