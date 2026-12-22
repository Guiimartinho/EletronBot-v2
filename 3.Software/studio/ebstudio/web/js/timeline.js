// The move editor's time line: a lane with the curve of each joint, the keys on top, and
// the playhead.

import { tracks } from './moves.js';

const PAD = 14;

export class Timeline {
  /** on: {seek(t), select(key), change(), end()}. `limits`: {joint: {min, max}}. */
  constructor(area, limits, faceUrl, on) {
    this.area = area;
    this.limits = limits;
    this.faceUrl = faceUrl;
    this.on = on;
    this.draft = null;
    this.selected = null;
    this.t = 0;
    this.canvas = area.querySelector('canvas');
    this.keys = area.querySelector('.keys');
    this.head = area.querySelector('.playhead');
    this.pointers();
    new ResizeObserver(() => this.draw()).observe(area);
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => this.draw());
  }

  get span() {
    return Math.max(3, (this.draft?.duration ?? 0) * 1.06 + 0.35);
  }

  x(t) {
    return PAD + (t / this.span) * (this.area.clientWidth - 2 * PAD);
  }

  time(x) {
    return Math.max(0, ((x - PAD) / (this.area.clientWidth - 2 * PAD)) * this.span);
  }

  show(draft, selected = null) {
    this.draft = draft;
    this.selected = selected;
    this.draw();
  }

  playhead(t) {
    this.t = t;
    this.head.style.transform = `translateX(${this.x(t)}px)`;
  }

  // ----------------------------------------------------------- drawing

  draw() {
    const { clientWidth: w, clientHeight: h } = this.area;
    if (!w || !this.draft) return;
    const scale = devicePixelRatio;
    this.canvas.width = Math.round(w * scale);
    this.canvas.height = Math.round(h * scale);
    const c = this.canvas.getContext('2d');
    c.scale(scale, scale);
    const css = getComputedStyle(this.area);
    const ink = css.getPropertyValue('--ink-3');
    const line = css.getPropertyValue('--line');
    const accent = css.getPropertyValue('--accent');
    const top = parseFloat(css.getPropertyValue('--lanes-top'));
    const lane = (h - top) / Object.keys(this.limits).length;

    // The seconds.
    const steps = [0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60];
    const step = steps.find((s) => this.x(s) - this.x(0) >= 44) ?? 120;
    c.font = `10.5px ${css.getPropertyValue('--mono')}`;
    c.textAlign = 'center';
    for (let i = 0; i * step <= this.span; i++) {
      const x = Math.round(this.x(i * step)) + 0.5;
      c.strokeStyle = line;
      c.beginPath();
      c.moveTo(x, 14);
      c.lineTo(x, h);
      c.stroke();
      c.fillStyle = ink;
      c.fillText(Number((i * step).toFixed(2)).toString(), x, 10);
    }

    const curves = tracks(this.draft.keys);
    const end = this.draft.duration;
    Object.entries(this.limits).forEach(([joint, { min, max }], i) => {
      const y0 = top + i * lane;
      const y = (v) => y0 + lane - 4 - ((v - min) / (max - min)) * (lane - 8);
      c.strokeStyle = line;
      c.beginPath();
      c.moveTo(0, Math.round(y0) + 0.5);
      c.lineTo(w, Math.round(y0) + 0.5);
      c.stroke();
      const curve = curves[joint];
      if (!curve) return;
      c.strokeStyle = accent;
      c.lineWidth = 1.6;
      c.beginPath();
      const n = Math.max(2, Math.ceil(this.x(end) - this.x(0)));
      for (let k = 0; k <= n; k++) c.lineTo(this.x((k / n) * end), y(curve.at((k / n) * end)));
      c.stroke();
      c.lineWidth = 1;
      c.fillStyle = accent;
      for (const key of this.draft.keys) {
        if (!(joint in key.joints)) continue;
        c.beginPath();
        c.arc(this.x(key.t), y(key.joints[joint]), key === this.selected ? 3.4 : 2.2, 0, 7);
        c.fill();
      }
    });
    this.drawKeys();
    this.playhead(this.t);
  }

  drawKeys() {
    const { keys } = this.draft;
    while (this.keys.children.length > keys.length) this.keys.lastChild.remove();
    while (this.keys.children.length < keys.length) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'key';
      button.append(document.createElement('i'), document.createElement('img'));
      button.lastChild.alt = '';
      this.keys.append(button);
    }
    keys.forEach((key, i) => {
      const button = this.keys.children[i];
      button.style.transform = `translateX(${this.x(key.t)}px)`;
      button.classList.toggle('selected', key === this.selected);
      button.setAttribute('aria-label', `${key.t.toFixed(2)} s`);
      button.setAttribute('aria-pressed', String(key === this.selected));
      const image = button.lastChild;
      image.hidden = !key.face;
      if (key.face && image.dataset.face !== key.face) {
        image.dataset.face = key.face;
        image.src = this.faceUrl(key.face);
      }
    });
  }

  // ----------------------------------------------------------- pointer

  pointers() {
    let drag = null;
    const at = (event) => this.time(event.clientX - this.area.getBoundingClientRect().left);
    this.area.addEventListener('pointerdown', (event) => {
      if (!this.draft || event.button !== 0) return;
      const button = event.target.closest('.key');
      this.area.setPointerCapture(event.pointerId);
      if (button) {
        const key = this.draft.keys[[...this.keys.children].indexOf(button)];
        drag = { id: event.pointerId, key, from: at(event) - key.t, moved: false };
        this.selected = key;
        this.on.select(key);
      } else {
        drag = { id: event.pointerId };
        this.selected = null;
        this.on.seek(Math.min(at(event), this.draft.duration));
      }
      this.draw();
    });
    this.area.addEventListener('pointermove', (event) => {
      if (drag?.id !== event.pointerId) return;
      if (!drag.key) {
        this.on.seek(Math.min(at(event), this.draft.duration));
        return;
      }
      let t = at(event) - drag.from;
      if (!event.shiftKey) t = Math.round(t * 20) / 20;       // to 0.05 s; Shift: freely
      if (!drag.moved && Math.abs(t - drag.key.t) < 0.02) return;
      drag.moved = true;
      this.draft.retime(drag.key, t);
      this.draw();
      this.on.change();
    });
    const end = (event) => {
      if (drag?.id !== event.pointerId) return;
      drag = null;
      this.on.end();
    };
    this.area.addEventListener('pointerup', end);
    this.area.addEventListener('pointercancel', end);
    // From the keyboard: the keys are buttons.
    this.keys.addEventListener('click', (event) => {
      if (event.detail !== 0) return;
      const key = this.draft.keys[[...this.keys.children].indexOf(event.target.closest('.key'))];
      this.selected = key;
      this.on.select(key);
      this.draw();
    });
  }
}
