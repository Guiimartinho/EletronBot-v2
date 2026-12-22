# Imitation - status

## Verified

| What | How | Result |
|---|---|---|
| Following a person | The drawn person of the demonstration, 16 s, whose angles are known | Never lost; the direction of the hands is off by 3° (median) |
| Waves | The same | Both found, and nothing else taken for one |
| From the points to the joints | Unit tests | Mirror and copy, arms partly out of the picture, no jumps, always in the robot's ranges |
| A photograph of a real person | A public-domain portrait, upright, turned by 25° and small, by hand | The points in place; the smile found |
| From the page to the robot | The Studio starts and stops it, with the emulated robot | It moves the robot, which rests at the end |
| Its cost | Windows 10, 32 threads, at 20 pictures a second | Nearly two processor cores and 370 MB; it starts in 0.6 s |

## Not verified yet

- **The expressions** other than a smile, on real faces.
- **Real people in front of a camera**, in different lights and distances: the thresholds
  (`SEEN`, the filter, `Waves`) come from the drawn person.
- **The robot itself**, and its camera, which is upside down: use the computer's own.
