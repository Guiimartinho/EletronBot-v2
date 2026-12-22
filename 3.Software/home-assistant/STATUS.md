# The robot in Home Assistant - status

## Verified

| What | How | Result |
|---|---|---|
| With Home Assistant | A real one, 2026.4.4, with Mosquitto and an emulated robot, on Linux | It finds the robot by itself: 17 entities, with no warning of theirs in its log. Every entity was used from Home Assistant and the robot obeyed within 0.4 s; what the robot does shows up there as fast |
| The examples in the README | The same | A wave turns a light off, another turns it on, and nothing happens by itself when the connection comes back; the message with a move, the message with an icon, and the REST command, whose attempt to start a program with the camera was refused |
| Off, on, and `--forget` | The same | Unavailable, back again, and nothing left |
| The messages | Tests with Mosquitto on Linux, and with the tests' own broker on Windows 10 and Linux | Orders, wrong orders, a user or password that is not right, the broker, the Studio or Home Assistant that go and come back |

## Not verified yet

- **An encrypted connection** (`mqtts://`), and Home Assistant's own Mosquitto add-on.
- `homeassistant.local` depends on the network: if the broker is not found, write its IP address.
