// The Studio's page: what the controls do, and what they show of the robot's state.

import { Api } from './api.js';
import { choose, eventName, faceName, language, moveName, t } from './i18n.js';
import { Draft, poseAt } from './moves.js';
import { RobotView } from './scene.js';
import { Timeline } from './timeline.js';

const $ = (id) => document.getElementById(id);
const api = new Api();
const draft = new Draft();
const faceUrl = (name) => `/api/expressions/${name}.png`;
const COLORS = [null, '#5fd7ff', '#7dffa8', '#ffd35c', '#ff8a5c', '#c9a2ff'];
const JOINTS = [
  ['head', [['head', 'tilt']]],
  ['body', [['body', 'turn']]],
  ['left_arm', [['left_pitch', 'raise'], ['left_roll', 'open']]],
  ['right_arm', [['right_pitch', 'raise'], ['right_roll', 'open']]],
];
const LANES = { head: 'head', left_roll: 'left_arm', left_pitch: 'left_arm', right_roll: 'right_arm',
  right_pitch: 'right_arm', body: 'body' };

let info = null;            // the joints, the expressions and the moves
let state = null;           // the robot, thirty times a second
let timeline = null;
let selected = null;        // the key being edited
let held = null;            // the slider under the user's finger
const sliders = {};

const view = new RobotView($('view'), {
  onDrag(part, values, phase) {
    if (phase === 'end') held = null;
    else if (state?.motors) send(values);
  },
  onLook: throttle(70, (x, y) => api.tell('face', { look: [x, y] })),
  onHover: (part) => { $('hint').textContent = t(part ? `hint_${part}` : 'hint'); },
});
view.load('/web/model/electronbot.glb').then(() => document.body.classList.add('ready'));

// ---------------------------------------------------------------- helpers

function throttle(ms, run) {
  let last = 0;
  return (...args) => {
    const now = performance.now();
    if (now - last < ms) return;
    last = now;
    run(...args);
  };
}

let toastTimer = 0;
/** A line at the bottom for a few seconds, maybe with a way back. */
function toast(text, undo = null) {
  const box = $('toast');
  box.querySelector('span').textContent = text;
  const button = box.querySelector('button');
  button.hidden = !undo;
  button.onclick = () => {
    box.hidden = true;
    undo();
  };
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, undo ? 9000 : 4000);
}

const attempt = (promise) => promise.catch(({ message, note }) => toast(note || message === 'offline' ? t(note || message) : message));
const clamp = (joint, angle) => Math.min(info.joints[joint].max, Math.max(info.joints[joint].min, angle));

// ----------------------------------------------------------------- joints

let waiting = null;
/** Move joints, at most once per picture on the screen, and put them in the pose being edited. */
function send(values) {
  const all = {};
  for (const [joint, angle] of Object.entries(values)) {
    all[joint] = clamp(joint, angle);
    if ($('both').checked && /^(left|right)_/.test(joint)) {
      all[joint.replace(/^\w+?_/, joint.startsWith('left') ? 'right_' : 'left_')] = all[joint];
    }
  }
  if (selected) {
    draft.pose(selected, all);
    timeline.draw();
    showEditor();
  }
  if (!waiting) {
    requestAnimationFrame(() => {
      api.tell('joints', waiting);
      waiting = null;
    });
  }
  waiting = { ...waiting, ...all };
}

function buildJoints() {
  const box = $('joints');
  box.replaceChildren();
  for (const [title, list] of JOINTS) {
    const group = document.createElement('fieldset');
    group.className = 'group';
    const legend = document.createElement('legend');
    legend.textContent = t(title);
    group.append(legend);
    for (const [joint, what] of list) {
      const { min, max } = info.joints[joint];
      const row = document.createElement('label');
      row.className = 'joint';
      row.innerHTML = '<span></span><span class="slide"><b></b><i></i><input type="range" step="0.5"></span><output></output>';
      row.firstChild.textContent = t(what);
      const slide = row.querySelector('.slide');
      const input = row.querySelector('input');
      input.min = min;
      input.max = max;
      input.setAttribute('aria-label', `${t(title)}: ${t(what)}`);
      slide.style.setProperty('--zero', -min / (max - min));
      input.addEventListener('input', () => {
        held = joint;
        send({ [joint]: Number(input.value) });
      });
      input.addEventListener('change', () => { held = null; });
      input.addEventListener('dblclick', () => send({ [joint]: 0 }));
      sliders[joint] = { input, slide, output: row.querySelector('output'), min, max };
      group.append(row);
    }
    box.append(group);
  }
}

function showJoints() {
  const { motors, target, joints } = state;
  for (const [joint, s] of Object.entries(sliders)) {
    const wanted = motors ? target[joint] : joints[joint];
    if (held !== joint && Number(s.input.value) !== wanted) s.input.value = wanted;
    s.input.disabled = !motors;
    const at = ((joints[joint] - s.min) / (s.max - s.min)).toFixed(4);
    if (s.at !== at) s.slide.style.setProperty('--at', s.at = at);
    const wrong = state.trouble[joint];
    const text = wrong ? t(wrong) : `${Math.round(joints[joint])}°`.replace('-', '−');
    if (s.output.textContent !== text) {
      s.output.textContent = text;
      s.output.title = wrong ? t(`${wrong}_help`) : '';
      s.output.classList.toggle('wrong', Boolean(wrong));
    }
  }
}

// ------------------------------------------------------------------ faces

function buildFaces() {
  $('faces').replaceChildren(...info.expressions.map((name) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.face = name;
    const image = document.createElement('img');
    image.src = faceUrl(name);
    image.alt = '';
    const label = document.createElement('span');
    label.textContent = faceName(name);
    button.append(image, label);
    button.addEventListener('click', () => {
      api.tell('face', { expression: name });
      if (!selected) return;
      selected.face = name;
      draft.dirty = true;
      timeline.draw();
      showEditor();
    });
    return button;
  }));
  const custom = document.createElement('input');
  custom.type = 'color';
  custom.value = '#ffffff';
  custom.title = t('custom_color');
  custom.setAttribute('aria-label', custom.title);
  custom.addEventListener('input', () => api.tell('face', { color: custom.value }));
  $('colors').replaceChildren(...COLORS.map((color) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.color = color ?? '';
    button.style.setProperty('--c', color ?? '#ffffff');
    button.setAttribute('aria-label', color ?? t('white'));
    button.addEventListener('click', () => api.tell('face', { color }));
    return button;
  }), custom);
}

async function showPicture(file) {
  await attempt(api.http('POST', 'picture', file));
}

// ------------------------------------------------------------------ moves

function buildMoves() {
  const button = (move) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.dataset.move = move.name;
    b.classList.toggle('own', move.own);
    b.textContent = moveName(move);
    b.addEventListener('click', () => attempt(openMove(move)));
    return b;
  };
  // The user's own first.
  $('moves').replaceChildren(...[...info.moves].sort((a, b) => b.own - a.own).map(button));
  delete shown.move;
  showEditor();
}

/** Put a move in the editor, keeping a way back to the one that was there. */
function edit(move) {
  const before = draft.dirty && draft.keys.length ? { ...draft.json(), name: draft.name } : null;
  draft.load(move);
  selected = null;
  timeline.show(draft);
  timeline.playhead(0);
  showEditor();
  if (before) {
    toast(t('replaced'), () => {
      draft.load(before);
      draft.dirty = true;
      timeline.show(draft);
      showEditor();
    });
  }
}

async function openMove({ name, title, own }) {
  const move = await api.http('GET', `moves/${name}`);
  move.title = moveName({ name, title, own });
  edit(move);
  await play();
}

async function play() {
  selected = null;
  timeline.show(draft);
  const move = draft.json();
  await api.ask('play', { move: { ...move, name: draft.name || move.name, title: draft.title || t('untitled') }, loop: draft.loop });
}

function addPose() {
  if (!state) return;
  const inside = !selected && timeline.t > 0.02 && timeline.t < draft.duration - 0.02;
  const at = inside ? timeline.t : draft.next();
  const last = draft.faces().filter(([time]) => time <= at).pop()?.[1];
  const key = draft.put(at, state.motors ? state.target : state.joints, state.expression !== last ? state.expression : null);
  selected = null;
  timeline.show(draft);
  timeline.playhead(key.t);
  showEditor();
}

function removePose() {
  if (!selected) return;
  const key = selected;
  selected = null;
  const kept = structuredClone(draft.keys);
  draft.remove(key);
  timeline.show(draft);
  showEditor();
  toast(t('delete_pose'), () => {
    draft.keys = kept;
    timeline.show(draft);
    showEditor();
  });
}

/** The robot as the move has it at time t. */
function pose(time) {
  if (!draft.keys.length || !state?.motors) return;
  api.tell('joints', poseAt(draft.keys, time, state.target));
  const face = draft.faces().filter(([at]) => at <= time + 1e-6).pop();
  if (face && face[1] !== state.expression) api.tell('face', { expression: face[1] });
}

async function save() {
  if (!draft.title.trim()) draft.title = t('untitled');
  const move = await api.http('PUT', `moves/${draft.json().name}`, draft.json());
  draft.name = move.name;
  draft.dirty = false;
  showEditor();
  toast(t('saved', { name: move.title }));
}

async function deleteMove() {
  const move = await api.http('GET', `moves/${draft.name}`);
  await api.http('DELETE', `moves/${draft.name}`);
  draft.dirty = false;
  edit(null);
  toast(t('deleted', { name: move.title }), () => attempt(api.http('PUT', `moves/${move.name}`, move)));
}

function exportMove() {
  const link = document.createElement('a');
  const move = draft.json();
  link.href = URL.createObjectURL(new Blob([JSON.stringify(move, null, 1)], { type: 'application/json' }));
  link.download = `${move.name}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

async function record() {
  if (state?.recording == null) {
    await api.ask('record', { on: true });
    return;
  }
  const clock = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  const move = await api.ask('record', { on: false, title: `${t('recorded')} ${clock}` });
  edit(move);
  draft.dirty = true;
  showEditor();
}

function showEditor() {
  if (!info) return;
  const some = draft.keys.length > 0;
  const own = info.moves.some((m) => m.own && m.name === draft.name);
  if (document.activeElement !== $('title')) $('title').value = draft.title;
  $('loop').checked = draft.loop;
  $('empty').hidden = some;
  $('play').disabled = !state?.move && (!some || !state?.motors);
  $('save').disabled = !some || !draft.dirty;
  $('export').disabled = !some;
  $('remove').hidden = !selected;
  $('delete').hidden = !own;
  $('new').hidden = !some;
  const seconds = selected ? selected.t.toFixed(2).replace('.', language() === 'pt' ? ',' : '.') : '';
  $('status').textContent = selected ? t('editing', { t: seconds }) : '';
}

// ----------------------------------------------------------- what it feels

const TRY = ['wave', 'left', 'right', 'clockwise', 'picked_up', 'shaken', 'put_down'];
let events = null;          // how many things the robot had noticed
let noticed = 0;            // until when the page says the last one

function buildSenses() {
  $('tries').replaceChildren(...TRY.map((event) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = eventName(event);
    button.addEventListener('click', () => attempt(api.ask('notice', { event })));
    return button;
  }));
}

function showSenses() {
  const { senses, reacts, robot } = state;
  view.hold(senses?.held, senses?.accel);
  if (senses && events !== null && senses.count !== events) {
    noticed = performance.now() + 5000;
    if (senses.event === 'shaken') view.shake();
  }
  events = senses ? senses.count : null;
  if (changed('reacts', reacts)) $('reacts').checked = reacts;
  if (changed('try', robot.emulated)) $('try').hidden = !robot.emulated;
  let wrong = '';
  if (robot.connected && !senses) wrong = 'no_senses';
  else if (senses && !senses.gestures) wrong = 'no_gestures';
  else if (senses && !senses.motion) wrong = 'no_motion';
  const news = senses && performance.now() < noticed;
  if (!changed('senses', news ? senses.event : wrong)) return;
  $('noticed').textContent = news ? t('noticed', { what: eventName(senses.event) }) : t(wrong || 'react_help');
  $('senses').classList.toggle('bad', !news && Boolean(wrong));
}

// ------------------------------------------------------------------ modes

const APPS = {
  mimic: { option: 'camera', label: (v) => (v === 'demo' ? t('camera_demo') : t('camera_n', { n: Number(v) + 1 })) },
  voice: { option: 'brain', label: (v) => t(`brain_${v}`), more: () => ({ language: language() }) },
  events: { option: 'sources', label: (v) => t(`source_${v}`), more: () => ({ language: language() }) },
  home: { more: () => ({ language: language() }) },
};

/** What a mode does, and what the choice made for it means. */
function help(name, choice) {
  const key = `${name}_help_${choice}`;
  const words = t(key);
  return words === key ? t(`${name}_help`) : words;
}

function buildApps() {
  $('apps').replaceChildren(...info.apps.map(({ name, missing, options, several, fields }) => {
    const { option, label, more = () => ({}) } = APPS[name] ?? {};
    const row = document.createElement('div');
    row.className = 'app';
    row.dataset.app = name;
    row.innerHTML = '<label class="switch"><input type="checkbox" role="switch"><i></i><span></span></label><p class="note"></p>';
    row.querySelector('span').textContent = t(`app_${name}`);
    const input = row.querySelector('input');
    input.disabled = Boolean(missing);
    const select = document.createElement('select');
    const boxes = [];
    if (several.includes(option) && !missing) {
      const kept = localStorage.getItem(`${name}.${option}`)?.split(',') ?? options[option];
      const group = document.createElement('div');
      group.className = 'several';
      for (const value of options[option]) {
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.value = value;
        box.checked = kept.includes(value);
        box.addEventListener('change', () => {
          localStorage.setItem(`${name}.${option}`, boxes.filter((b) => b.checked).map((b) => b.value).join(','));
          input.disabled = !boxes.some((b) => b.checked);
        });
        const line = document.createElement('label');
        line.className = 'check';
        line.append(box, label(value));
        boxes.push(box);
        group.append(line);
      }
      row.append(group);
    } else if (option && !missing) {
      select.replaceChildren(...options[option].map((v) => new Option(label(v), v)));
      select.value = localStorage.getItem(`${name}.${option}`) ?? options[option][0];
      select.setAttribute('aria-label', t(`app_${name}`));
      select.addEventListener('change', () => {
        localStorage.setItem(`${name}.${option}`, select.value);
        delete shown[`app ${name}`];
        if (state) showApps();
      });
      row.append(select);
    }
    const written = missing ? [] : Object.entries(fields).map(([field, { type, value, set }]) => {
      const box = document.createElement('input');
      Object.assign(box, { type, name: field, value, autocomplete: 'off', spellcheck: false });
      box.placeholder = type === 'password' && set ? '••••••••' : t(`${field}_example`);
      const line = document.createElement('label');
      line.className = 'field';
      line.append(t(`field_${field}`), box);
      row.append(line);
      return box;
    });
    input.addEventListener('change', () => {
      const value = boxes.length ? boxes.filter((b) => b.checked).map((b) => b.value).join(',') : select.value;
      const chosen = input.checked ? { ...(option && { [option]: value }), ...more() } : {};
      // A password that is left empty is the one it already has.
      for (const box of input.checked ? written : []) if (box.value || box.type !== 'password') chosen[box.name] = box.value.trim();
      attempt(api.ask('app', { name, on: input.checked, ...chosen }));
    });
    row.querySelector('.note').textContent = missing ? t('needs', { command: missing }) : help(name, select.value);
    return row;
  }));
}

function showApps() {
  for (const row of $('apps').children) {
    const name = row.dataset.app;
    const { on = false, note = '' } = state.apps[name] ?? {};
    if (!changed(`app ${name}`, `${on}|${note}`)) continue;
    row.querySelector('input').checked = on;
    const select = row.querySelector('select');
    for (const e of row.querySelectorAll('select, .several input, .field input')) e.disabled = on;
    const { missing } = info.apps.find((a) => a.name === name);
    if (!missing) row.querySelector('.note').textContent = note ? t(note) : help(name, select?.value);
    row.classList.toggle('bad', !on && Boolean(note));
  }
  $('running').hidden = !Object.values(state.apps).some((a) => a.on);
  if (!state.apps.mimic?.on) $('camera').hidden = true;
}

// ------------------------------------------------------------- on its own

const EVENTS = ['wave', 'near', 'away', 'up', 'down', 'left', 'right', 'clockwise', 'counterclockwise', 'picked_up', 'shaken',
  'put_down'];
let card = null;            // the one in the robot's head, and the clips on it
let nextLook = null;
let giving = false;         // this page gives it a clip: a large file takes a while to get to the Studio

function amount(kb) {
  const [n, unit] = kb < 1000 ? [kb, 'KB'] : kb < 1000 * 1024 ? [kb / 1024, 'MB'] : [kb / 1024 ** 2, 'GB'];
  return `${n.toLocaleString(language(), { maximumFractionDigits: n < 10 ? 1 : 0 })} ${unit}`;
}

const when = (event) => (event ? eventName(event) : t('now_and_then'));

function buildWhen() {
  const chosen = $('clip-when').value;
  $('clip-when').replaceChildren(...['', ...EVENTS].map((event) => new Option(when(event), event)));
  $('clip-when').value = chosen;
}

/** Ask the robot for its card, if somebody is looking; without one, again a little later. */
async function loadClips() {
  clearTimeout(nextLook);
  if ($('page-alone').hidden || !state) return;
  card = await api.http('GET', 'clips');
  if (card.note === 'no_card') nextLook = setTimeout(() => attempt(loadClips()), 4000);
  showClips();
}

function clipRow({ name, size, event }) {
  const row = document.createElement('li');
  row.innerHTML = '<b></b><button type="button" class="quiet"></button><span></span>';
  row.querySelector('b').textContent = when(event);
  row.querySelector('span').textContent = `${name}, ${amount(size / 1024)}`;
  const button = row.querySelector('button');
  button.textContent = t('remove');
  button.setAttribute('aria-label', t('remove_clip', { name }));
  // There is no way back from this one: it asks once.
  button.addEventListener('click', () => {
    if (button.dataset.sure) {
      attempt(api.http('DELETE', `clips/${encodeURIComponent(name)}`));
      return;
    }
    button.dataset.sure = 'yes';
    button.textContent = t('sure');
    setTimeout(() => {
      delete button.dataset.sure;
      button.textContent = t('remove');
    }, 4000);
  });
  return row;
}

function showClips() {
  const { card: there, clips, note } = card;
  const lines = there ? [t('card_size', { size: amount(there.size), free: amount(there.free) })] : [t(note)];
  if (there && state.robot.emulated) lines.push(t('emulated_card'));
  if (there && !clips.length) lines.push(t('no_clips'));
  const text = `${lines.join('. ')}.`;
  if ($('card').textContent !== text) $('card').textContent = text;
  $('card').classList.toggle('bad', !there);
  const place = ({ event }) => EVENTS.indexOf(event);
  clips.sort((a, b) => place(a) - place(b) || a.name.localeCompare(b.name, undefined, { numeric: true }));
  $('clips').replaceChildren(...clips.map(clipRow));
  showGoing();
}

/** How a clip that goes to the card is doing, whoever sends it. */
function showGoing() {
  const going = giving || state.clip != null;
  const percent = Math.round(state.clip * 100);
  $('clip-going').hidden = !going;
  $('clip-new').hidden = going || !card?.card;
  $('clip-doing').textContent = percent ? t('sending', { n: percent }) : t('preparing');
  const bar = $('clip-going').querySelector('progress');
  if (percent) bar.value = percent;
  else bar.removeAttribute('value');
}

async function keep(file, title) {
  const about = new URLSearchParams({ event: $('clip-when').value, title });
  giving = true;
  showGoing();
  try {
    const { name } = await api.http('POST', `clips?${about}`, file);
    toast(t('kept', { name }));
  } finally {
    giving = false;
    showGoing();
  }
}

// ------------------------------------------------------ the robot's firmware

let updating = false;       // this page gives it a new one

/** How a new firmware is doing, whoever sends it. */
function showUpdate() {
  const { robot, update, here } = state;
  const going = updating || update != null;
  const percent = Math.round((update?.sent ?? 0) * 100);
  const words = { version: update?.version, n: percent };
  $('firmware-new').hidden = going || !here || !robot.firmware;
  $('firmware-going').hidden = !going;
  $('firmware-doing').textContent = percent === 100 ? t('update_restarts', words) : percent ? t('update_going', words) : t('preparing');
  const bar = $('firmware-going').querySelector('progress');
  if (percent && percent < 100) bar.value = percent;
  else bar.removeAttribute('value');
}

async function updateFirmware(file) {
  updating = true;
  showUpdate();
  try {
    const { version } = await api.http('POST', 'firmware', file);
    toast(t('updated', { version }));
  } finally {
    updating = false;
    showUpdate();
  }
}

// ------------------------------------------------------------- everything

const shown = {};
/** Whether `value` changed since the last time, to touch the page only then. */
function changed(what, value) {
  if (shown[what] === value) return false;
  shown[what] = value;
  return true;
}

function showState() {
  const { robot, motors, move, recording, update } = state;
  view.setPose(state.joints);
  showJoints();
  if (changed('motors', motors)) {
    $('motors').checked = motors;
    $('limp').hidden = motors;
    showEditor();
  }
  if (changed('face', state.expression)) {
    for (const b of $('faces').children) b.setAttribute('aria-pressed', String(b.dataset.face === state.expression));
  }
  if (changed('color', state.color)) {
    for (const b of $('colors').children) b.setAttribute('aria-pressed', String((b.dataset.color ?? '-') === (state.color ?? '')));
  }
  if (changed('picture', state.picture)) $('picture-off').hidden = !state.picture;
  if (changed('move', move?.name)) {
    for (const b of $('moves').children) b.setAttribute('aria-pressed', String(b.dataset.move === move?.name));
    showEditor();
    $('play').lastElementChild.textContent = t(move ? 'stop' : 'play');
    $('play').querySelector('path').setAttribute('d', move ? 'M3 3h10v10H3z' : 'M4 2.5v11l9-5.5z');
  }
  showSenses();
  showApps();
  if (changed('card', `${state.robot.connected}|${state.robot.where}`)) attempt(loadClips());
  if (changed('clip', state.clip == null ? null : Math.round(state.clip * 100))) showGoing();
  // Another page, or another program, may be playing something else.
  if (move && move.name === (draft.name || draft.json().name)) timeline.playhead(move.t);
  if (changed('recording', recording == null ? null : Math.floor(recording * 10))) {
    $('record').classList.toggle('on', recording != null);
    $('record').lastElementChild.textContent = recording == null ? t('record') : `${t('recording')} (${recording.toFixed(1)} s)`;
  }
  if (changed('update', `${update && Math.round(update.sent * 100)}|${update?.version}|${robot.firmware}`)) showUpdate();
  const label = update ? t('updating') : robot.connected ? t(robot.emulated ? 'emulated' : 'usb') : t('no_robot');
  if (changed('robot', `${label}|${robot.error}|${robot.detail}`)) {
    $('link').className = `chip ${robot.connected ? 'on' : 'bad'}`;
    $('link-text').textContent = label;
  }
  if (changed('here', state.here)) $('apps-away').hidden = state.here;
  if (changed('door', `${state.here}|${state.door}`)) showDoor();
  if ($('link-menu').matches(':popover-open')) {
    const about = [robot.firmware && t('firmware', { version: robot.firmware }), robot.detail, t('fps', { n: state.fps })];
    $('link-detail').textContent = robot.connected ? about.filter(Boolean).join(', ') : robot.error;
  }
}

/** The door to the network. Only the Studio's own computer opens it and closes it; on a server
 *  it is always open, and every page shows the code for the next device. */
function showDoor() {
  const { door, here } = state;
  $('door').hidden = !here && !door;
  $('door-switch').hidden = !here;
  $('door-on').checked = Boolean(door);
  $('door').classList.toggle('on', Boolean(door));
  $('door-help').hidden = Boolean(door);
  $('door-open').hidden = !door;
  if (!door) return;
  $('door-code').src = `/api/door.svg?${Date.now()}`;
  $('door-url').textContent = door;
  $('door-lock').textContent = here ? t('door_lock') : t('door_key');
}

/** Build what depends on the language and on the robot's joints, faces and moves. */
function build() {
  buildJoints();
  buildFaces();
  buildMoves();
  buildSenses();
  buildApps();
  buildWhen();
  if (card) showClips();
  $('lanes').replaceChildren(...Object.keys(info.joints).map((joint) => {
    const what = JOINTS.flatMap(([, list]) => list).find(([name]) => name === joint)[1];
    const label = document.createElement('span');
    label.textContent = `${t(LANES[joint])}: ${t(what)}`;
    return label;
  }));
  $('hint').textContent = t('hint');
  for (const key of Object.keys(shown)) delete shown[key];
  if (state) showState();
}

api.addEventListener('info', ({ detail }) => {
  info = detail;
  timeline ??= new Timeline($('area'), info.joints, faceUrl, {
    seek: (time) => {
      selected = null;
      timeline.playhead(time);
      pose(time);
      showEditor();
    },
    select: (key) => {
      selected = key;
      timeline.playhead(key.t);
      pose(key.t);
      showEditor();
    },
    change: () => {
      if (selected) timeline.playhead(selected.t);
      showEditor();
    },
    end: () => {},
  });
  timeline.show(draft, selected);
  build();
});
api.addEventListener('state', ({ detail }) => {
  state = detail;
  if (info) showState();
});
api.addEventListener('moves', ({ detail }) => {
  info.moves = detail.moves;
  buildMoves();
});
api.addEventListener('clips', () => attempt(loadClips()));
api.addEventListener('failed', ({ detail }) => toast(detail));
api.addEventListener('online', ({ detail }) => {
  if (detail) return;
  $('link').className = 'chip bad';
  $('link-text').textContent = t(state?.here === false ? 'shut' : 'offline');
  delete shown.robot;
});
let displays = 0;
api.addEventListener('display', async ({ detail }) => {
  if (new Uint8Array(await detail.slice(0, 1).arrayBuffer())[0] === 0xff) {     // a JPEG: a camera's
    const camera = $('camera');
    URL.revokeObjectURL(camera.src);
    camera.src = URL.createObjectURL(detail);
    camera.hidden = !state?.apps.mimic?.on;
    return;
  }
  const mine = ++displays;
  const image = await createImageBitmap(detail);
  if (mine === displays) {                    // a newer one may be ready before it
    view.setDisplay(image);
    $('mini').getContext('2d').drawImage(image, 0, 0, 64, 64);
  }
  image.close();
});

function openTab(name) {
  for (const tab of document.querySelectorAll('[role=tab]')) {
    const open = tab.id === `tab-${name}`;
    tab.setAttribute('aria-selected', String(open));
    tab.tabIndex = open ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !open;
  }
}
for (const tab of document.querySelectorAll('[role=tab]')) {
  tab.addEventListener('click', () => {
    openTab(tab.id.slice(4));
    localStorage.setItem('tab', tab.id.slice(4));
    attempt(loadClips());
  });
  tab.addEventListener('keydown', ({ key }) => {
    const other = { ArrowLeft: tab.previousElementSibling, ArrowRight: tab.nextElementSibling }[key];
    if (!other) return;
    other.click();
    other.focus();
  });
}
openTab(document.getElementById(`tab-${localStorage.getItem('tab')}`) ? localStorage.getItem('tab') : 'joints');

for (const button of document.querySelectorAll('[data-view]')) button.addEventListener('click', () => view.view(button.dataset.view));
$('xray').addEventListener('click', ({ currentTarget }) => {
  const on = currentTarget.getAttribute('aria-pressed') !== 'true';
  currentTarget.setAttribute('aria-pressed', String(on));
  view.setXray(on);
});
$('center').addEventListener('click', () => attempt(api.ask('center')));
$('motors').addEventListener('change', async ({ target }) => {
  await attempt(api.ask('motors', { on: target.checked }));
  delete shown.motors;
});
$('reacts').addEventListener('change', async ({ target }) => {
  await attempt(api.ask('react', { on: target.checked }));
  delete shown.reacts;
});
$('door-on').addEventListener('change', async ({ target }) => {
  await attempt(api.ask('door', { on: target.checked }));
  delete shown.door;
});
for (const button of document.querySelectorAll('[data-where]')) {
  button.addEventListener('click', () => {
    attempt(api.ask('robot', { where: button.dataset.where }));
    $('link-menu').hidePopover();
  });
}
$('play').addEventListener('click', () => attempt(state?.move ? api.ask('stop') : play()));
$('record').addEventListener('click', () => attempt(record()));
$('add').addEventListener('click', addPose);
$('remove').addEventListener('click', removePose);
$('title').addEventListener('input', ({ target }) => {
  draft.title = target.value;
  draft.dirty = true;
  $('save').disabled = !draft.keys.length;
});
$('loop').addEventListener('change', ({ target }) => {
  draft.loop = target.checked;
  draft.dirty = true;
  showEditor();
});
$('save').addEventListener('click', () => attempt(save()));
$('delete').addEventListener('click', () => attempt(deleteMove()));
$('export').addEventListener('click', exportMove);
$('new').addEventListener('click', () => edit(null));
$('picture').addEventListener('change', ({ target }) => {
  if (target.files[0]) showPicture(target.files[0]);
  target.value = '';
});
$('clip-file').addEventListener('change', ({ target }) => {
  if (target.files[0]) attempt(keep(target.files[0], target.files[0].name));
  target.value = '';
});
$('firmware-new').addEventListener('click', () => $('firmware-file').click());
$('firmware-file').addEventListener('change', ({ target }) => {
  if (target.files[0]) attempt(updateFirmware(target.files[0]));
  target.value = '';
});
$('clip-now').addEventListener('click', () => attempt(keep(undefined, state.picture ? '' : faceName(state.face))));
$('picture-off').addEventListener('click', () => attempt(api.ask('clear')));
$('language').addEventListener('change', ({ target }) => {
  localStorage.setItem('language', target.value);
  choose(target.value);
  if (info) build();
});

// Files dropped on the robot: a picture for its display, or a move.
const stage = $('stage');
stage.addEventListener('dragover', (event) => {
  event.preventDefault();
  stage.classList.add('dropping');
});
stage.addEventListener('dragleave', () => stage.classList.remove('dropping'));
stage.addEventListener('drop', async (event) => {
  event.preventDefault();
  stage.classList.remove('dropping');
  const file = event.dataTransfer.files[0];
  if (!file) return;
  if (!file.name.endsWith('.json')) {
    showPicture(file);
    return;
  }
  try {
    edit(JSON.parse(await file.text()));
    draft.dirty = true;
    await attempt(play());
  } catch (error) {
    toast(error.message);
  }
});

document.addEventListener('keydown', (event) => {
  if (event.target.closest('input:not([type=range]):not([type=checkbox]), select, [popover]')) return;
  if (event.key === ' ' && !event.target.closest('button')) {
    event.preventDefault();
    $('play').click();
  } else if (event.key === 'Delete' || event.key === 'Backspace') removePose();
});

// The key came in a cookie: out of the address bar, and of the history.
if (location.search) history.replaceState(null, '', '/');

const wanted = localStorage.getItem('language') ?? (navigator.language.startsWith('pt') ? 'pt' : 'en');
$('language').value = wanted;
choose(wanted);
$('link-text').textContent = t('connecting');
$('play').lastElementChild.textContent = t('play');
$('record').lastElementChild.textContent = t('record');
