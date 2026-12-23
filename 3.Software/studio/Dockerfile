# ElectronBot Studio on a server: compose.yaml, next to this file, builds and starts it. The
# folder above (3.Software) is the context, because the Studio needs the host SDK too.
FROM python:3.13-slim AS sdk
RUN apt-get update \
	&& apt-get install -y --no-install-recommends cmake g++ libusb-1.0-0-dev make pkg-config \
	&& rm -rf /var/lib/apt/lists/*
COPY electronbot-sdk/CMakeLists.txt /sdk/
COPY electronbot-sdk/cmake /sdk/cmake
COPY electronbot-sdk/include /sdk/include
COPY electronbot-sdk/src /sdk/src
COPY electronbot-sdk/tools /sdk/tools
RUN cmake -S /sdk -B /build -DCMAKE_BUILD_TYPE=Release -DEB_BUILD_TESTS=OFF \
	&& cmake --build /build --parallel 4 \
	&& cmake --install /build --prefix /out

FROM python:3.13-slim
RUN apt-get update \
	&& apt-get install -y --no-install-recommends libusb-1.0-0 \
	&& rm -rf /var/lib/apt/lists/*
COPY studio/requirements.txt /app/studio/
# OpenCV reads the videos that become clips for the robot's card.
RUN pip install --no-cache-dir --root-user-action ignore -r /app/studio/requirements.txt opencv-python-headless
COPY --from=sdk /out /opt/electronbot
COPY electronbot-sdk/python /app/electronbot-sdk/python
COPY studio/studio.py /app/studio/
COPY studio/ebstudio /app/studio/ebstudio

# plugdev is the group that opens the robot on USB (electronbot-sdk/udev).
RUN useradd --groups plugdev robot && install -d -o robot /moves
USER robot
WORKDIR /app/studio
ENV ELECTRONBOT_SDK=/opt/electronbot/lib/libelectronbot.so PYTHONUNBUFFERED=1
EXPOSE 8023
# As Ctrl+C does: the robot goes to the middle, and its motors are turned off.
STOPSIGNAL SIGINT
CMD ["python", "studio.py", "--no-browser", "--lan", "--moves", "/moves"]
