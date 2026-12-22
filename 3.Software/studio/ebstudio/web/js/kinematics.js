// Where the robot's parts are in a pose: the same joints as in
// 4.CAD-Model/animation/motion.py. The numbers (axes and points, in millimetres, in the CAD
// assembly's frame) come with the 3D model, in its root node's extras.
//
// Plain arithmetic, with nothing from the browser or three.js: the tests run it in Node.js
// and compare it with motion.py.

const RAD = Math.PI / 180;

/** A right-handed turn about `axis` through `point`: {q: [x, y, z, w], p: [x, y, z]}. */
export function turn(axis, degrees, point) {
  const [ax, ay, az] = axis;
  const size = Math.hypot(ax, ay, az);
  const s = Math.sin((degrees * RAD) / 2) / size;
  const q = [ax * s, ay * s, az * s, Math.cos((degrees * RAD) / 2)];
  const r = rotate(q, point);
  return { q, p: [point[0] - r[0], point[1] - r[1], point[2] - r[2]] };
}

export function rotate([x, y, z, w], [vx, vy, vz]) {
  const tx = 2 * (y * vz - z * vy);
  const ty = 2 * (z * vx - x * vz);
  const tz = 2 * (x * vy - y * vx);
  return [vx + w * tx + (y * tz - z * ty), vy + w * ty + (z * tx - x * tz), vz + w * tz + (x * ty - y * tx)];
}

function side(joints, roll, pitch) {
  const { shoulder, arm, gear16, lever, rod } = joints.side;
  const travel = rod.offset * Math.sin(roll * RAD);
  return {
    shoulder: turn(shoulder.axis, -pitch, shoulder.point),       // positive pitch: the arm comes forward
    arm: turn(arm.axis, -roll, arm.point),                       // positive roll: the arm opens
    rod: { q: [0, 0, 0, 1], p: rod.axis.map((a) => a * travel) },
    gear16: turn(gear16.axis, pitch * gear16.ratio, gear16.point),
    lever: turn(lever.axis, Math.asin(travel / rod.arm) / RAD, lever.point),
  };
}

/** Each moving node's place in its parent, by the node's name in the model. The right
 * side's nodes stand in a mirrored frame, so they turn as the left ones do. */
export function links(joints, pose) {
  const out = {
    body: turn(joints.body.axis, -pose.body, joints.body.point),
    head: turn(joints.head.axis, -pose.head, joints.head.point),  // positive: looks up
  };
  for (const name of ['left', 'right']) {
    const parts = side(joints, pose[`${name}_roll`], pose[`${name}_pitch`]);
    for (const [part, place] of Object.entries(parts)) out[`${name}_${part}`] = place;
  }
  return out;
}
