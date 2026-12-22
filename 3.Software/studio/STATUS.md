# ElectronBot Studio - status

## Verified

| What | Where | Result |
|---|---|---|
| The engine: joints, speeds, the rule for raised arms, moves, recording, face, pictures | Unit tests with a clock moved by hand | Whatever the targets, the joints stay in range, under their speeds, and a raised arm open |
| Reacting to a hand, and to being lifted, shaken and put down | The same, with the emulated robot; the page in Chrome | It answers and goes back to the pose it had. A move, a program or a person that uses the joints comes first; in somebody's hands only the face answers |
| The server: page, commands, WebSocket, saving moves, errors | Tests with real HTTP requests | A page of another web site, another host name, or a device without the key gets 403 |
| Other devices | Tests with real connections; the page at a phone's size, with touches, through this computer's network address (Chrome 159 on Windows 10) | The QR code is read back as the address; a finger moves the robot; when it is turned off, they are out at once and the old key does not work |
| The page's joints and curves | Its JavaScript run in Node.js | The same as the CAD animation's and the engine's |
| The 3D model | Its file read back | The size of the CAD assembly, 113 mm tall; 93,000 triangles in 1.5 MB |
| The robot emulated by the host SDK | Windows 10, with the SDK built with Visual Studio; Linux (the CI) | The frames and set-points go through the SDK's protocol code and come back |
| The page | Chrome 159 on Windows 10, in English and Portuguese, light and dark, and at a phone's size | Taking the robot by its parts, sliders, expressions, making, dragging, recording, saving and deleting moves, losing the server and finding it again |
| Its cost | Windows 10 | About 10 % of one processor core and 60 MB; 60 pictures a second in the page |

## Not verified yet

- **A robot on USB**: no board yet. What the Studio does with one (motors off at first, joints
  measured, unplugging) is tested with a stand-in.
- **Reacting to a real hand**: the same.
- **Recording by hand**, with the motors off: it needs the real servos' measurements.
- **Top speeds** (`SPEED` in `ebstudio/joints.py`): a cautious choice, not measured on
  the robot.
- Firefox and Safari, and a real phone.
