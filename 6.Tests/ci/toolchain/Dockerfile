# ElectronBot CI toolchain.
#
# One image runs every stage of run-all.sh: the Zephyr builds for the real
# boards, the twister suites on native_sim with coverage, the Renode emulation
# and the Python tests of the host software. Only what those stages use is
# installed: the minimal Zephyr SDK with the ARM toolchain (not the 2 GB full
# SDK) and the portable Renode.
FROM debian:trixie

ARG ZEPHYR_VERSION=v4.5.1
ARG ZEPHYR_SDK_VERSION=1.0.1
ARG RENODE_VERSION=1.17.1

ENV DEBIAN_FRONTEND=noninteractive
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# Host tools for Zephyr (cmake, ninja, dtc, gperf), the host compiler with the
# 32-bit multilib that native_sim builds with, and lcov for the C coverage.
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      git cmake ninja-build gperf ccache device-tree-compiler make file \
      gcc g++ gcc-multilib g++-multilib xz-utils wget ca-certificates \
      python3 python3-venv python3-dev libmagic1 lcov \
 && rm -rf /var/lib/apt/lists/*

# Python in its own environment: west and the Zephyr build and test
# requirements of the pinned release.
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir -q --upgrade pip \
 && /opt/venv/bin/pip install --no-cache-dir -q \
      -r "https://raw.githubusercontent.com/zephyrproject-rtos/zephyr/${ZEPHYR_VERSION}/scripts/requirements-base.txt" \
      -r "https://raw.githubusercontent.com/zephyrproject-rtos/zephyr/${ZEPHYR_VERSION}/scripts/requirements-build-test.txt" \
      tabulate natsort cbor psutil
ENV PATH=/opt/venv/bin:$PATH

# Zephyr SDK: the minimal bundle plus the arm-zephyr-eabi GNU toolchain only.
RUN wget -q -O /tmp/sdk.tar.xz \
      "https://github.com/zephyrproject-rtos/sdk-ng/releases/download/v${ZEPHYR_SDK_VERSION}/zephyr-sdk-${ZEPHYR_SDK_VERSION}_linux-x86_64_minimal.tar.xz" \
 && tar -xf /tmp/sdk.tar.xz -C /opt && rm /tmp/sdk.tar.xz \
 && cd "/opt/zephyr-sdk-${ZEPHYR_SDK_VERSION}" && ./setup.sh -t arm-zephyr-eabi -c

# Renode, portable build (it carries its own .NET runtime), and the Python
# packages its Robot Framework test runner needs.
RUN wget -q -O /tmp/renode.tar.gz \
      "https://github.com/renode/renode/releases/download/v${RENODE_VERSION}/renode-${RENODE_VERSION}.linux-portable.tar.gz" \
 && mkdir -p /opt/renode && tar -xzf /tmp/renode.tar.gz -C /opt/renode --strip-components=1 && rm /tmp/renode.tar.gz \
 && pip install --no-cache-dir -q -r /opt/renode/tests/requirements.txt

ENV PATH=/opt/renode:$PATH \
    ZEPHYR_TOOLCHAIN_VARIANT=zephyr \
    ZEPHYR_SDK_INSTALL_DIR=/opt/zephyr-sdk-${ZEPHYR_SDK_VERSION} \
    ZEPHYR_VERSION=${ZEPHYR_VERSION} \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/work/home \
    CCACHE_DIR=/work/ccache

# The host software and its tests, after the toolchains: these packages change
# more often. OpenCV is the contrib build, headless: it has the KCF and CSRT
# trackers and, from OpenCV 5 on, the Haar face detector.
RUN pip install --no-cache-dir -q \
      pytest-cov opencv-contrib-python-headless numpy pillow pyvirtualcam

# The host SDK (3.Software/electronbot-sdk): libusb for its Linux build, and
# MinGW-w64 to cross-compile its Windows DLL (C only, Win32 threads).
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      pkg-config libusb-1.0-0-dev gcc-mingw-w64-x86-64-win32 \
 && rm -rf /var/lib/apt/lists/*

# The Studio (3.Software/studio) and its modes: what they use, Node.js for the
# tests of its page, and an MQTT broker for those of the Home Assistant bridge.
RUN pip install --no-cache-dir -q aiohttp segno paho-mqtt psutil icalendar recurring-ical-events \
 && apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends nodejs mosquitto \
 && rm -rf /var/lib/apt/lists/*

# What imgtool uses, the bootloader's tool (MCUboot, in the Zephyr workspace) that makes the
# head's update file.
RUN pip install --no-cache-dir -q cbor2 cryptography

# Check the tools (with a throw-away home: tools write their settings there).
RUN export HOME=/tmp && cmake --version | head -1 && west --version && dtc --version \
 && "$(find "$ZEPHYR_SDK_INSTALL_DIR" -name arm-zephyr-eabi-gcc -type f | head -1)" --version | head -1 \
 && renode --version | head -1 && python3 -c "import cv2, numpy, PIL, pytest_cov; cv2.TrackerCSRT.create(); cv2.CascadeClassifier(); print('opencv', cv2.__version__)" \
 && echo "libusb $(pkg-config --modversion libusb-1.0)" && x86_64-w64-mingw32-gcc --version | head -1 \
 && echo "node $(node --version)" && python3 -c "import aiohttp, paho.mqtt; print('aiohttp', aiohttp.__version__, 'paho', paho.mqtt.__version__)" \
 && { mosquitto -h || true; } | head -1

# Last step: the work and report volumes start out owned by the user the
# container runs as (a new named volume copies the image directory).
RUN mkdir -p /work/home /reports && chown -R 1000:1000 /work /reports

WORKDIR /repo
