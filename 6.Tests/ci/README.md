# CI: builds, tests, coverage and emulation

Every check of this repository runs in one toolchain container, on any
machine with Docker. A small web server in the container publishes the
results as an HTML report.

| Stage | What it does |
|---|---|
| `workspace` | Zephyr workspace in the `electronbot-work` volume, from `2.Firmware/electronbot-zephyr/west.yml` (Zephyr v4.5.1, CMSIS, the STM32 HAL, the FAT file system and MCUboot only) |
| `sdk` | The host SDK (`3.Software/electronbot-sdk`): built for Linux with coverage and tested (`ctest`) against its emulated robot, then cross-compiled for Windows x64 with MinGW-w64; the report links the Windows `electronbot.dll` and `electronbot-cli.exe` with their SHA-256 |
| `python` | `pytest` over `2.Firmware`, `3.Software`, `4.CAD-Model` and the bring-up check (`6.Tests/bring-up`), with line coverage; the SDK's Python binding, the webcam app and the bring-up check load the `sdk` stage's library |
| `webcam` | The webcam-follow app (`3.Software/webcam-follow`) driving its emulated robot for the 14 s scripted visit: a log, charts of where the person is and where the robot points, and an animation of what the app saw |
| `zephyr` | Twister on `native_sim`: the firmware's own code against an emulated LCD, emulated servos, emulated sensors, an emulated microSD card, an emulated flash and a host on a virtual USB bus (which runs the host SDK's protocol code in some cases), with coverage of the firmware sources (lcov). The report shows a frame of the stream as the LCD got it, and the robot's own faces |
| `builds` | The firmware for the real boards (`electronbot_f405`, and the ServoDrive reference board), with memory use. For the head, the report has the file that [updates a robot over USB](../../2.Firmware/electronbot-zephyr/README.md#a-new-firmware-over-usb) (`.bin`), and the one that a programmer puts in the first time, with the bootloader (`.hex`) |
| `renode` | The head's bootloader and firmware on Renode's STM32F4 model: without a microSD card, with one, and while the bootloader swaps two firmwares |
| `report` | `index.html` from all of the above |

Stages that do not need each other run at the same time, in three lanes: `sdk`, `python` and
`webcam`; `zephyr`; `builds` and `renode`. The `workspace` comes before them and the `report`
after. Each lane keeps to its own share of the container's processors, so that one does not take
the time from the tests of another that measure it. With fewer than two processors for each, they
run one after another. In the output, each stage's lines come together, when it ends.

## The toolchain image

[`toolchain/Dockerfile`](toolchain/Dockerfile): Debian trixie with:
- CMake, Ninja, `dtc`, `gcc-multilib` (for 32-bit `native_sim`) and `lcov`;
- the minimal Zephyr SDK 1.0.1 with only the ARM toolchain (about 170 MB instead of the 2 GB full SDK);
- Renode 1.17.1 (portable);
- the Zephyr Python requirements, and in their own layer those of MCUboot's `imgtool`, which makes the firmware's update file;
- the host software's packages, in their own layer: `pytest-cov`, OpenCV with the contrib modules (headless; the KCF and CSRT trackers, and the Haar detector of OpenCV 5), NumPy, Pillow and pyvirtualcam;
- for the Studio and its modes, in their own layer: aiohttp and what else they use, Node.js to run the page's JavaScript in the tests, and Mosquitto, the MQTT broker, for those of the Home Assistant bridge;
- for the host SDK, in their own layer: `libusb-1.0-0-dev` and `pkg-config`, and MinGW-w64 (C, Win32 threads) for the Windows build. The Windows build downloads the libusb source it pins (about 650 KB) once, into its build folder in `/work`.

The `python` and `webcam` stages download the webcam app's face-detection model (YuNet, about 230 KB) and the imitation's three networks (22 MB) once, into `/work/models`; all are pinned and checked against their SHA-256.

The image takes about 3 GB, and the Zephyr workspace about 2 GB in its volume.

## On a Docker host

```sh
docker compose -f 6.Tests/ci/compose.yaml up -d --build
docker compose -f 6.Tests/ci/compose.yaml exec ci bash /repo/6.Tests/ci/run-all.sh
```

The report is at `http://<host>:3030`. Set `ELECTRONBOT_CI_PORT` to use another port. Stages can be run on their own, for example `run-all.sh zephyr report`.

Everything is named `electronbot-*`, so nothing touches other containers on the host:
- the compose project, the container and the network;
- the `electronbot-work` and `electronbot-reports` volumes.

The repository is mounted read-only, and the container is limited to 6 CPUs and 8 GB of memory.

To remove it all:

```sh
docker compose -f 6.Tests/ci/compose.yaml down -v && docker image rm electronbot-ci:1
```

## From a working copy, on a remote Docker host

[`remote.sh`](remote.sh) copies the working tree to a host over SSH and drives the container there:

```sh
6.Tests/ci/remote.sh HOST DIR up        # first time: build the image, start the container
6.Tests/ci/remote.sh HOST DIR run       # copy the working tree, run every stage
6.Tests/ci/remote.sh HOST DIR run zephyr report
6.Tests/ci/remote.sh HOST DIR down
```

`HOST` is an SSH destination and `DIR` the folder for this project on it. Only what the CI reads is copied:
- this fork's folders;
- the original firmware and SDK sources that the reference tests compare against;
- the CAD export zip, if it is present locally.

Settings that belong to one particular host, such as another port or dashboard labels, go in `DIR/local.override.yaml` on that host. `remote.sh` adds that file to the compose files when it exists.
