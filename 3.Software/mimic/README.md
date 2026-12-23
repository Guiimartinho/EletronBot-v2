# Imitation

The robot does as you do: raise an arm, turn, nod or wave, and so does it. Smile, and it
smiles. It works from an ordinary camera, on Windows 10/11 and Linux, and runs on the
processor.

![A drawn person waves and raises their arms, and the robot does the same](mimic.webp)

## Start

From the [Studio](../studio/)'s page: *Modes*, choose the camera and turn on *Imitate you*. The
list also has a demonstration without a camera, the one in the picture.

It needs OpenCV, besides what the Studio needs:

```bash
pip install -r 3.Software/mimic/requirements.txt
```

The first time, it downloads the three networks it uses (22 MB, checked against their
SHA-256). Or from a terminal, with the Studio running:

```bash
python 3.Software/mimic/mimic.py --camera 0        # or demo, or a video file
```

| Option | What it does |
|---|---|
| `--copy` | Your right arm moves the robot's right arm. By default it is a mirror: it moves the arm on that side |
| `--no-face` | Leaves the robot's expression alone |
| `--fps N` | At most N pictures a second (20) |
| `--studio URL` | A Studio [on another computer](../studio/README.md#on-a-server): the address that its page shows in *Phone* |

**The camera's pictures stay on your computer.** They are not saved, and the Studio shows the
preview only to pages open on the same computer. One on another computer gets the robot's pose, and no preview.

## How it works

```
camera -> person detector -> pose, 33 points -> the robot's six joints -> Studio -> robot
          (only when it        \-> expression of the face -> the robot's expression
           sees nobody)         \-> waves
```

- **The arms.** How high your hand is becomes the arm's pitch, and how far out, its roll. The
  robot's arm has no elbow, so with the hand up, the forearm's swing is the roll: a wave looks
  like one.
- **The body** turns with your shoulders and your face; **the head** nods with yours. What
  counts as straight ahead is learned from you in half a minute, since each person and each
  camera has its own.
- **The face.** Your expression, when it is clear for a moment: happy, surprised, sad, angry,
  scared, disdain. The eyes look at you.
- **Waving** at it makes it excited.
- When nobody is there for 1.5 s, it goes back to the middle.

The angles pass through a filter that is slow with what trembles and quick with what moves. The
Studio then keeps the robot within its ranges and speeds, and an arm raised beside the head open.

| File | What |
|---|---|
| `ebmimic/pose.py` | The person's 33 points: the two networks of MediaPipe, run by OpenCV |
| `ebmimic/imitate.py` | From the points to the joints; waves |
| `ebmimic/mood.py` | The expression of the face |
| `ebmimic/figure.py` | The drawn person of the demonstration and of the tests |
| `ebmimic/__main__.py` | The program: the camera on one side, the Studio on the other |
| `ebmimic/models.py` | Downloads the networks, into `models/` |

The networks are the [OpenCV Zoo](https://github.com/opencv/opencv_zoo)'s, under the Apache License 2.0:
person detection and pose by Google's MediaPipe, and facial expression recognition.

## Tests

`python -m pytest 3.Software/mimic`. The drawn person has known angles, so the tests compare the
pose, the robot's arms and the waves with the truth, over the whole demonstration; and one starts
the program from the Studio, as the page does. Those with the networks are skipped until they are
downloaded. [STATUS.md](STATUS.md) says what is verified.
