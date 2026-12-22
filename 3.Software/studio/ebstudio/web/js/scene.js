// The robot in 3D. It shows a pose and what is on the display, and lets you take the robot
// by the head, the body or an arm and move it.

import * as THREE from '../vendor/three.min.js';
import { links } from './kinematics.js';

const FLOOR = -0.47;                    // the base's underside; one unit is 100 mm
const VIEWS = {                         // azimuth and elevation (degrees), 0 in front of it
  home: [20, 12], front: [0, 4], side: [90, 6], back: [180, 10],
};
const DISTANCE = 4.1;
const TARGET = new THREE.Vector3(0, 0.1, 0);
const EYES = new THREE.Vector3(0, 0.41, 0);
const UP = new THREE.Vector3(0, 1, 0);

export class RobotView {
  /** onDrag({joint: degrees, ...}, 'start' | 'move' | 'end'), onLook(x, y), onHover(part). */
  constructor(canvas, { onDrag, onLook, onHover }) {
    this.canvas = canvas;
    this.on = { drag: onDrag, look: onLook, hover: onHover };
    this.pose = { head: 0, left_roll: 0, left_pitch: 0, right_roll: 0, right_pitch: 0, body: 0 };
    this.shown = { ...this.pose };
    this.nodes = {};
    this.shells = [];
    this.xray = 0;
    this.xrayGoal = 0;
    this.flight = null;
    this.held = false;
    this.accel = [0, 0, 1];
    this.shaken = 100;                  // seconds since it was

    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;

    this.scene = new THREE.Scene();
    const room = new THREE.PMREMGenerator(this.renderer);
    this.scene.environment = room.fromScene(new THREE.RoomEnvironment(), 0.04).texture;
    this.scene.environmentIntensity = 0.75;
    const key = new THREE.DirectionalLight(0xffffff, 2.4);
    key.position.set(1.6, 3.2, 2.4);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    Object.assign(key.shadow.camera, { left: -1, right: 1, top: 1.2, bottom: -1, near: 0.5, far: 8 });
    key.shadow.radius = 7;
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.006;
    const rim = new THREE.DirectionalLight(0xbfd4ff, 1.8);
    rim.position.set(-2.2, 1.6, -2.6);
    this.scene.add(key, rim);
    this.floor = new THREE.Mesh(new THREE.CircleGeometry(4, 48), new THREE.ShadowMaterial({ opacity: 0.26 }));
    this.floor.rotation.x = -Math.PI / 2;
    this.floor.position.y = FLOOR;
    this.floor.receiveShadow = true;
    this.scene.add(this.floor);

    this.camera = new THREE.PerspectiveCamera(26, 1, 0.1, 30);
    this.orbit = new THREE.OrbitControls(this.camera, canvas);
    Object.assign(this.orbit, { enableDamping: true, dampingFactor: 0.12, enablePan: false, minDistance: 1.6,
      maxDistance: 9, maxPolarAngle: Math.PI * 0.56, rotateSpeed: 0.8 });
    this.orbit.target.copy(TARGET);
    this.place(...VIEWS.home);

    this.display = document.createElement('canvas');
    this.display.width = this.display.height = 240;
    this.texture = new THREE.CanvasTexture(this.display);
    this.texture.colorSpace = THREE.SRGBColorSpace;
    this.texture.flipY = false;
    this.texture.anisotropy = 4;

    this.pointers();
    new ResizeObserver(() => this.resize()).observe(canvas.parentElement);
    this.resize();
    this.renderer.setAnimationLoop((now) => this.frame(now));
  }

  async load(url) {
    const { scene } = await new THREE.GLTFLoader().loadAsync(url);
    this.root = scene.getObjectByName('electronbot');
    this.joints = this.root.userData;
    this.root.scale.multiplyScalar(10);
    const seen = new Set();
    scene.traverse((o) => {
      this.nodes[o.name] ??= o;
      if (!o.isMesh) return;
      const { material } = o;
      o.castShadow = o.receiveShadow = material.name !== 'glass' && material.name !== 'screen';
      if (seen.has(material)) return;
      seen.add(material);
      if (material.name.startsWith('shell-')) this.shells.push(material);
      if (material.name === 'glass') material.depthWrite = false;
    });
    const screen = this.nodes.screen;
    screen.material = new THREE.MeshBasicMaterial({ map: this.texture, toneMapped: false });
    this.whole = scene;
    this.scene.add(scene);
    this.apply();
  }

  setPose(pose) {
    this.pose = pose;
  }

  /** What the robot's display shows, as an image. */
  setDisplay(image) {
    const c = this.display.getContext('2d');
    c.drawImage(image, 0, 0, 240, 240);
    this.texture.needsUpdate = true;
  }

  /** Whether somebody has the robot in their hands. It then leans as `accel` says: in g,
      forwards, to its left, up. */
  hold(held, accel) {
    this.held = Boolean(held);
    if (accel) this.accel = accel;
  }

  shake() {
    this.shaken = 0;
  }

  setXray(on) {
    this.xrayGoal = on ? 1 : 0;
  }

  view(name) {
    const [azimuth, elevation] = VIEWS[name];
    const offset = this.camera.position.clone().sub(this.orbit.target);
    const r = offset.length();
    let from = Math.atan2(offset.x, offset.z);
    const to = (azimuth * Math.PI) / 180;
    from += 2 * Math.PI * Math.round((to - from) / (2 * Math.PI));      // the short way round
    this.flight = { t: 0, from: [from, Math.asin(offset.y / r), r], to: [to, (elevation * Math.PI) / 180, DISTANCE] };
  }

  place(azimuth, elevation, r = DISTANCE, unit = Math.PI / 180) {
    const a = azimuth * unit;
    const e = elevation * unit;
    this.camera.position.set(r * Math.cos(e) * Math.sin(a), r * Math.sin(e), r * Math.cos(e) * Math.cos(a)).add(TARGET);
    this.camera.lookAt(TARGET);
  }

  // ------------------------------------------------------------ frames

  resize() {
    const { clientWidth: w, clientHeight: h } = this.canvas.parentElement;
    if (!w || !h) return;
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    // On a narrow view the robot's width decides, not its height.
    this.camera.fov = w / h < 0.95 ? Math.min(60, 26 * (0.95 / (w / h))) : 26;
    this.camera.updateProjectionMatrix();
  }

  frame(now) {
    const dt = Math.min(0.1, (now - (this.last ?? now)) / 1000);
    this.last = now;
    // The poses come 30 times a second: this fills the frames between them.
    const k = 1 - Math.exp(-dt / 0.03);
    for (const joint of Object.keys(this.shown)) this.shown[joint] += k * (this.pose[joint] - this.shown[joint]);
    if (this.root) {
      this.apply();
      this.carry(dt);
    }
    if (Math.abs(this.xrayGoal - this.xray) > 0.002) {
      this.xray += (1 - Math.exp(-dt / 0.09)) * (this.xrayGoal - this.xray);
      const clear = this.xray > 0.01;
      for (const material of this.shells) {
        material.opacity = 1 - 0.9 * this.xray;
        if (material.transparent === clear) continue;
        material.transparent = clear;
        material.depthWrite = !clear;
        material.needsUpdate = true;
      }
    }
    if (this.flight) {
      const f = this.flight;
      f.t = Math.min(1, f.t + dt / 0.6);
      const u = f.t * f.t * (3 - 2 * f.t);
      this.place(...f.from.map((v, i) => v + (f.to[i] - v) * u), 1);
      if (f.t === 1) this.flight = null;
    }
    this.orbit.update();
    this.renderer.render(this.scene, this.camera);
  }

  /** The whole robot: on the table, or lifted, leaning and shaken. */
  carry(dt) {
    const { position, quaternion } = this.whole;
    const k = 1 - Math.exp(-dt / 0.12);
    this.shaken += dt;
    position.x = 0.08 * Math.sin(38 * this.shaken) * Math.exp(-this.shaken / 0.25);
    position.y += k * ((this.held ? 0.17 : 0) - position.y);
    const [forwards, left, up] = this.held ? this.accel : [0, 0, 1];
    quaternion.slerp(quaternion.clone().setFromUnitVectors(new THREE.Vector3(left, up, forwards).normalize(), UP), k);
  }

  apply() {
    for (const [name, { q, p }] of Object.entries(links(this.joints, this.shown))) {
      const node = this.nodes[name];
      node.quaternion.set(...q);
      node.position.set(...p);
    }
  }

  // ----------------------------------------------------------- pointer

  /** The part under the pointer that can be taken: "head", "body", "left", "right". */
  pick(event) {
    if (!this.root) return null;
    const box = this.canvas.getBoundingClientRect();
    const at = new THREE.Vector2(((event.clientX - box.left) / box.width) * 2 - 1,
      1 - ((event.clientY - box.top) / box.height) * 2);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(at, this.camera);
    let node = ray.intersectObject(this.root, true)[0]?.object;
    for (; node; node = node.parent) {
      if (node.name === 'head' || node.name === 'body') return node.name;
      if (/^(left|right)_(arm|shoulder)$/.test(node.name)) return node.name.split('_')[0];
    }
    return null;
  }

  pointers() {
    const { canvas } = this;
    let drag = null;
    canvas.addEventListener('pointerdown', (event) => {
      this.flight = null;
      const part = event.button === 0 ? this.pick(event) : null;
      if (!part) return;
      event.stopImmediatePropagation();       // the camera stays where it is
      canvas.setPointerCapture(event.pointerId);
      // The way that opens the arm, on the screen: outwards from the body.
      const right = new THREE.Vector3().setFromMatrixColumn(this.camera.matrixWorld, 0);
      const yaw = (this.pose.body * Math.PI) / 180;
      const left = new THREE.Vector3(Math.cos(yaw), 0, Math.sin(yaw));
      const facing = right.dot(left);
      drag = { part, x: event.clientX, y: event.clientY, from: { ...this.pose }, id: event.pointerId,
        out: Math.abs(facing) > 0.25 ? Math.sign(facing) * (part === 'left' ? 1 : -1) : 0,
        front: Math.cos(yaw) * this.camera.position.z >= 0 ? 1 : -1 };
      canvas.classList.add('dragging');
      this.on.drag(part, {}, 'start');
    }, { capture: true });
    canvas.addEventListener('pointermove', (event) => {
      if (drag?.id === event.pointerId) {
        const dx = event.clientX - drag.x;
        const dy = event.clientY - drag.y;
        const scale = 620 / canvas.clientHeight;
        const from = drag.from;
        let values;
        if (drag.part === 'head') values = { head: from.head - dy * 0.16 * scale, body: from.body - dx * 0.45 * scale };
        else if (drag.part === 'body') values = { body: from.body - dx * 0.45 * scale };
        else {
          values = { [`${drag.part}_pitch`]: from[`${drag.part}_pitch`] - dy * 0.8 * scale,
            [`${drag.part}_roll`]: from[`${drag.part}_roll`] + dx * drag.out * 0.25 * scale };
        }
        this.on.drag(drag.part, values, 'move');
        return;
      }
      if (event.buttons) return;
      // The eyes look at the pointer, from where they are on the screen.
      const box = canvas.getBoundingClientRect();
      const eyes = EYES.clone().project(this.camera);
      const reach = 0.42 * box.height;
      this.on.look((event.clientX - box.left - ((eyes.x + 1) / 2) * box.width) / reach,
        (event.clientY - box.top - ((1 - eyes.y) / 2) * box.height) / reach);
      const part = this.pick(event);
      if (part !== this.hovered) {
        this.hovered = part;
        canvas.classList.toggle('grab', Boolean(part));
        this.on.hover(part);
      }
    });
    const end = (event) => {
      if (drag?.id !== event.pointerId) return;
      const { part } = drag;
      drag = null;
      canvas.classList.remove('dragging');
      this.on.drag(part, {}, 'end');
    };
    canvas.addEventListener('pointerup', end);
    canvas.addEventListener('pointercancel', end);
  }
}
