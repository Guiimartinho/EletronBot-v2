# The robot in Home Assistant

[Home Assistant](https://www.home-assistant.io) sees the robot as one more device of the house, and automations can use
it: it says that the laundry is done, celebrates when somebody arrives, and goes to sleep when
the lights go out. And a wave at the robot can turn on a lamp. It runs on Windows 10/11 and Linux.

![The robot's page in Home Assistant: sliders for its joints, its expression, its eyes as a light, a move, and the picture of its display](home-assistant.png)

## Start

1. Home Assistant talks with the robot through an **MQTT broker**. If yours has none, install the
   *Mosquitto broker* add-on, or [Mosquitto](https://mosquitto.org) anywhere in the house, and add the
   [MQTT integration](https://www.home-assistant.io/integrations/mqtt/).
2. `pip install -r 3.Software/home-assistant/requirements.txt`
3. On the [Studio](../studio/)'s page: *Modes*, *Home Assistant*. Write the broker's address, its user and its password,
   and turn it on.

The robot is then in *Settings, Devices*, with nothing else to configure. Without the page, with
the Studio running:

```bash
python 3.Software/home-assistant/home.py --broker 192.168.0.10 --user robot
```

| Option | What it does |
|---|---|
| `--broker WHERE` | `HOST`, `HOST:PORT`, or `mqtts://HOST` for an encrypted connection (`homeassistant.local`) |
| `--user NAME` | If the broker asks for one. The password is asked for, or taken from the variable `EB_PASSWORD` |
| `--language en` or `pt` | Of the names in Home Assistant. The page uses its own language |
| `--topic NAME` | What its messages begin with (`electronbot`). A second robot needs another |
| `--forget` | Takes the robot out of Home Assistant |
| `--studio URL` | A Studio [on another computer](../studio/README.md#on-a-server): the address that its page shows in *Phone* |

## What there is

| In Home Assistant | What it is |
|---|---|
| `notify.electronbot_message` | A message, shown on the robot's display |
| `select.electronbot_expression` | Its expression |
| `select.electronbot_move` | The move that it is doing; choose one to start it, or *Still* to stop it. Your own moves are there too |
| `light.electronbot_eyes` | Its eyes, with their colour. Turned off, it sleeps |
| `image.electronbot_display` | What is on its display |
| `number.electronbot_head`, `_body`, `_left_pitch`, `_left_roll`, `_right_pitch`, `_right_roll` | Its joints, in degrees |
| `button.electronbot_center`, `switch.electronbot_motors` | All the joints to the middle; the motors |
| `event.electronbot_noticed` | What it [noticed](../../2.Firmware/electronbot-zephyr/README.md#what-it-notices): `wave`, `left`, `right`, `up`, `down`, `near`, `away`, `clockwise`, `counterclockwise`, `picked_up`, `put_down`, `shaken` |
| `binary_sensor.electronbot_held` | Whether somebody has it in their hands |
| `sensor.electronbot_robot`, `binary_sensor.electronbot_trouble` | How it is connected; whether a joint is blocked |

Two examples, for `automations.yaml`:

```yaml
- alias: A wave at the robot turns the lamp on or off
  triggers:
    - trigger: state
      entity_id: event.electronbot_noticed
      not_from: unavailable
  conditions:
    - condition: state
      entity_id: event.electronbot_noticed
      attribute: event_type
      state: wave
  actions:
    - action: light.toggle
      target:
        entity_id: light.desk

- alias: The laundry is done
  triggers:
    - trigger: state
      entity_id: binary_sensor.washing_machine
      to: "off"
  actions:
    - action: notify.send_message
      target:
        entity_id: notify.electronbot_message
      data:
        message: The laundry is done
    - action: select.select_option
      target:
        entity_id: select.electronbot_move
      data:
        option: Celebrate
```

A message can also have an icon, a colour and a duration, like the Studio's
[cards](../studio/README.md#api):

```yaml
    - action: mqtt.publish
      data:
        topic: electronbot/message/set
        payload: '{"text": "Doorbell", "icon": "bell", "color": "#ffd35c", "seconds": 10}'
```

## Without a broker

Home Assistant can also use the Studio's API directly. Let other devices in, on the Studio's page or
with `--lan`, with a key of your own (`--key`, or the variable `EBSTUDIO_KEY`), and write this in
`configuration.yaml`:

```yaml
rest_command:
  electronbot:
    url: "http://192.168.0.20:8023/api/{{ command }}"
    method: post
    headers:
      Authorization: "Bearer YOUR-KEY"
    payload: "{{ args | default({}) | to_json }}"
```

```yaml
    - action: rest_command.electronbot
      data:
        command: play
        args: {name: wave}
```

This only gives orders: Home Assistant does not see how the robot is.

## Its messages

For other programs that use MQTT, such as Node-RED or openHAB:

| Topic | |
|---|---|
| `electronbot/status` | `online` or `offline`, also when the computer goes off without a word |
| `electronbot/KEY` | How it is: `expression`, `move`, `eyes` (JSON), `display` (a PNG), `motors`, `robot`, `trouble`, `held`, and each joint |
| `electronbot/noticed` | `{"event_type": "wave"}`, when it happens |
| `electronbot/KEY/set` | The same, to change it, and `message` and `center`. An expression or a move can also have its name in the API, such as `happy` |
| `electronbot/do/COMMAND` | A command of the [Studio's API](../studio/README.md#api), with its arguments in JSON: `joints`, `center`, `stop`, `face`, `speak`, `card`, `clear`, `play`, `pause`, `seek`, `motors` |

What the robot is asked to do goes through the Studio, with all that
[keeps it safe](../studio/README.md#what-keeps-the-robot-safe). Nobody can start the other modes from here, because
some use the camera or the microphone, nor let other devices in.

A joint is told only after it has been still for two seconds, so a dance does not fill Home
Assistant's history.

## Files

| File | What |
|---|---|
| `ebhome/robot.py` | The robot as a device: its entities, what they show and what they do |
| `ebhome/bridge.py` | The connection to the broker, and the messages |
| `ebhome/words.py` | The names, in English and Portuguese |
| `ebhome/__main__.py` | The program |

## Tests

`python -m pytest 3.Software/home-assistant`. They use a real Studio with an emulated robot and a broker: Mosquitto if it is
installed, and a small one of their own. [STATUS.md](STATUS.md) says what is verified.
