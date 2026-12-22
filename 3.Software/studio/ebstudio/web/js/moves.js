// Moves in the browser: the same curves as ebstudio/moves.py, and what the editor does to
// a move's keys. Nothing here touches the page: the tests run it in Node.js.

/** One joint's values over time: smooth, at rest at both ends, never beyond the keys on
 * either side (monotone cubic interpolation, Fritsch and Butland). */
export class Track {
  constructor(points) {
    this.t = points.map((p) => p[0]);
    this.v = points.map((p) => p[1]);
    const n = points.length;
    const step = [];
    const rate = [];
    for (let i = 0; i + 1 < n; i++) {
      step.push(this.t[i + 1] - this.t[i]);
      rate.push((this.v[i + 1] - this.v[i]) / step[i]);
    }
    this.slope = new Array(n).fill(0);
    for (let i = 1; i + 1 < n; i++) {
      if (rate[i - 1] * rate[i] > 0) {
        const a = 2 * step[i] + step[i - 1];
        const b = step[i] + 2 * step[i - 1];
        this.slope[i] = (a + b) / (a / rate[i - 1] + b / rate[i]);
      }
    }
  }

  at(t) {
    const n = this.t.length;
    if (t < this.t[0]) return this.v[0];
    if (t >= this.t[n - 1]) return this.v[n - 1];
    let i = 0;
    while (this.t[i + 1] <= t) i++;
    const h = this.t[i + 1] - this.t[i];
    const u = (t - this.t[i]) / h;
    return (1 + 2 * u) * (1 - u) ** 2 * this.v[i] + u * (1 - u) ** 2 * h * this.slope[i]
      + u * u * (3 - 2 * u) * this.v[i + 1] + u * u * (u - 1) * h * this.slope[i + 1];
  }
}

/** The joints' curves of a list of keys: {joint: Track}. */
export function tracks(keys) {
  const points = {};
  for (const key of keys) {
    for (const [joint, angle] of Object.entries(key.joints)) (points[joint] ??= []).push([key.t, angle]);
  }
  return Object.fromEntries(Object.entries(points).map(([joint, p]) => [joint, new Track(p)]));
}

/** The pose at time t; joints that the move never names come from `rest`. */
export function poseAt(keys, t, rest) {
  const pose = { ...rest };
  for (const [joint, track] of Object.entries(tracks(keys))) pose[joint] = track.at(t);
  return pose;
}

/** A file name for a title, as moves.slug() in Python. */
export function slug(title) {
  const plain = title.normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase();
  return plain.replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 64).replace(/-+$/, '') || 'move';
}

const round = (v, digits) => Number(v.toFixed(digits));

/** The move being edited. Its keys are always in order, the first one at 0. */
export class Draft {
  constructor(move = null) {
    this.load(move);
  }

  load(move) {
    this.name = move?.name ?? '';
    this.title = move?.title ?? '';
    this.loop = Boolean(move?.loop);
    this.keys = (move?.keys ?? []).map((k) => ({ t: k.t, joints: { ...k.joints }, ...(k.face ? { face: k.face } : {}) }));
    this.dirty = false;
  }

  get duration() {
    return this.keys.length ? this.keys[this.keys.length - 1].t : 0;
  }

  /** The keys' faces: [t, name], where the expression changes. */
  faces() {
    return this.keys.filter((k) => k.face).map((k) => [k.t, k.face]);
  }

  /** Put a pose at time t: a new key, or the one that is there. Returns the key. */
  put(t, joints, face = null) {
    if (!this.keys.length) t = 0;
    t = round(Math.max(0, t), 3);
    let key = this.keys.find((k) => Math.abs(k.t - t) < 0.02);
    if (!key) {
      key = { t, joints: {} };
      this.keys.push(key);
      this.keys.sort((a, b) => a.t - b.t);
    }
    this.pose(key, joints);
    if (face) key.face = face;
    return key;
  }

  /** Change some joints of a key. */
  pose(key, joints) {
    for (const [joint, angle] of Object.entries(joints)) key.joints[joint] = round(angle, 1);
    this.dirty = true;
  }

  /** Take a key to another time, between its neighbours. The first one stays at 0. */
  retime(key, t) {
    const i = this.keys.indexOf(key);
    if (i <= 0) return;
    const next = this.keys[i + 1];
    key.t = round(Math.min(Math.max(t, this.keys[i - 1].t + 0.03), next ? next.t - 0.03 : 600), 3);
    this.dirty = true;
  }

  remove(key) {
    const i = this.keys.indexOf(key);
    if (i < 0) return;
    this.keys.splice(i, 1);
    const first = this.keys[0]?.t ?? 0;
    for (const k of this.keys) k.t = round(k.t - first, 3);
    this.dirty = true;
  }

  /** The time for the next pose: after the last one. */
  next() {
    return this.keys.length ? round(this.duration + 0.5, 3) : 0;
  }

  json() {
    const title = this.title.trim();
    return { format: 1, name: slug(title), title, loop: this.loop, keys: this.keys };
  }
}
