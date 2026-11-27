// Three.js scene, room layout, furniture and vendor stalls.
import * as THREE from '../vendor/three.module.js';
import { createBumperArena } from '../bumper-cars.js';

export function createScene(office) {
  const { mount, data } = office;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#101b2b');
  scene.fog = new THREE.Fog('#101b2b', 120, 240);
  const camera = new THREE.PerspectiveCamera(43, 1, .1, 150);
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = false;
  mount.prepend(renderer.domElement);
  renderer.domElement.setAttribute('aria-label', 'Mô hình 3D công ty với các phòng ban, nhân vật Liêm\'s, quán ăn, khu vui chơi và ngân hàng');
  renderer.domElement.setAttribute('role', 'img');
  mount.querySelector('.office-loading').remove();

  scene.add(new THREE.HemisphereLight('#dff4ff', '#34415a', 2.4));
  const sunlight = new THREE.DirectionalLight('#fff1d0', 2.5);
  sunlight.position.set(-15, 25, 15);
  scene.add(sunlight);

  const material = (color, metalness = 0) => new THREE.MeshStandardMaterial({ color, roughness: .76, metalness });
  const floor = material('#24344b');
  const wall = material('#55677e');
  const desk = material('#c6a783');
  const dark = material('#263243');
  const light = material('#eff7ff');
  const teal = material('#58d6c1');
  const gold = material('#f7c66a');
  const lavender = material('#b9a1fa');
  const roomColors = ['#5bcbb6', '#ffad86', '#a5a0f5', '#f0be79', '#77c5ef', '#ef9db7', '#b4d889', '#8bdac7'];
  const leisureZ = 15 + Math.max(0, Math.ceil(data.departments.length / 4) - 2) * 11.5;
  const leisure = [
    { name: 'QUÁN TRÀ SỮA', x: -13.5, z: leisureZ, color: '#e4a5d5' },
    { name: 'BÚN RIÊU', x: -4.5, z: leisureZ, color: '#f4a36f' },
    { name: 'HỦ TIẾU', x: 4.5, z: leisureZ, color: '#edc47d' },
    { name: 'KHU VUI CHƠI', x: 13.5, z: leisureZ, color: '#a69cf1' },
    { name: 'NGÂN HÀNG LIEM COIN', x: 0, z: leisureZ + 8, color: '#d6ad64' },
  ];
  const publishedRooms = new Map((data.layout?.objects || []).filter((item) => item.type === 'room')
    .map((item) => [item.department_id, item]));
  const roomCenters = data.departments.map((department, index) => ({
    id: department.id, name: department.name,
    x: publishedRooms.get(department.id)?.x ?? [-13.5, -4.5, 4.5, 13.5][index % 4],
    z: publishedRooms.get(department.id)?.z ?? -6 + Math.floor(index / 4) * 11.5,
    color: roomColors[index % roomColors.length],
  }));
  const roomById = new Map(roomCenters.map((room) => [room.id, room]));
  const roomSignTargets = [];

  function box(parent, width, height, depth, color, x, y, z, radius = 0) {
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, height, depth), typeof color === 'string' ? material(color) : color);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    return mesh;
  }
  function cylinder(parent, top, bottom, height, color, x, y, z, sides = 12) {
    const mesh = new THREE.Mesh(new THREE.CylinderGeometry(top, bottom, height, sides), typeof color === 'string' ? material(color) : color);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    return mesh;
  }
  function sphere(parent, radius, color, x, y, z, width = 16, height = 12) {
    const mesh = new THREE.Mesh(new THREE.SphereGeometry(radius, width, height), typeof color === 'string' ? material(color) : color);
    mesh.position.set(x, y, z);
    parent.add(mesh);
    return mesh;
  }
  function oval(parent, color, x, y, z, sx, sy, sz) {
    const mesh = sphere(parent, 1, color, x, y, z, 24, 18);
    mesh.scale.set(sx, sy, sz);
    return mesh;
  }
  function faceLine(parent, points, color, thickness = .014) {
    const curve = new THREE.CatmullRomCurve3(points.map(([x, y, z]) => new THREE.Vector3(x, y, z)));
    const mesh = new THREE.Mesh(new THREE.TubeGeometry(curve, 10, thickness, 5, false), material(color));
    parent.add(mesh);
    return mesh;
  }
function sign(parent, value, x, y, z, width = 5.3, kind = 'room') {
    const canvas = document.createElement('canvas');
    canvas.width = 512; canvas.height = 96;
    const context = canvas.getContext('2d');
    context.fillStyle = kind === 'name' ? 'rgba(10,34,49,.96)' : 'rgba(17,28,44,.88)';
    context.roundRect(3, 3, 506, 90, 18); context.fill();
    if (kind === 'name') {
      context.strokeStyle = '#94e7d8'; context.lineWidth = 4;
      context.roundRect(3, 3, 506, 90, 18); context.stroke();
    }
    context.font = kind === 'name' ? '800 46px system-ui, sans-serif' : '700 32px system-ui, sans-serif';
    context.textAlign = 'center'; context.textBaseline = 'middle';
    context.fillStyle = '#f8fbff';
    const label = value.length > 24 ? `${value.slice(0, 22)}…` : value;
    context.fillText(label, 256, 48, 480);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, transparent: true, depthTest: false }));
    sprite.position.set(x, y, z);
    sprite.scale.set(width, width * .188, 1);
    parent.add(sprite);
    return sprite;
  }

  const farthestZ = Math.max(leisureZ + 15, ...roomCenters.map((r) => r.z + 4));
  box(scene, 40, .65, farthestZ + 14, floor, 0, -.4, (farthestZ - 12) / 2);
  box(scene, 39, .025, 3.7, '#39556e', 0, .025, 0);
  box(scene, 39, .025, 2.4, '#39556e', 0, .03, leisureZ - 4.8);
  for (let x = -18; x <= 18; x += 3) {
    box(scene, 1.5, .026, .04, '#6d8aa0', x, .05, 0);
    box(scene, 1.5, .026, .04, '#6d8aa0', x, .05, leisureZ - 4.8);
  }
  for (const room of roomCenters) {
    box(scene, 8.2, .09, 6.5, room.color, room.x, .055, room.z);
    box(scene, 8.2, .78, .16, wall, room.x, .47, room.z - 3.2);
    box(scene, .16, .78, 6.5, wall, room.x - 4.06, .47, room.z);
    box(scene, .16, .78, 6.5, wall, room.x + 4.06, .47, room.z);
    box(scene, 7.6, .05, .4, '#a9bdd3', room.x, .13, room.z + 2.8);
    const roomSign = sign(scene, room.name.toUpperCase(), room.x, 2.7, room.z - 3.1, 6.1);
    roomSign.userData.departmentId = room.id;
    roomSignTargets.push(roomSign);
    for (const offset of [-2.2, 0, 2.2]) {
      box(scene, 1.65, .15, .9, desk, room.x + offset, .64, room.z - .75);
      box(scene, .12, .53, .12, dark, room.x + offset - .68, .35, room.z - .75);
      box(scene, .12, .53, .12, dark, room.x + offset + .68, .35, room.z - .75);
      box(scene, .78, .58, .08, dark, room.x + offset, 1.03, room.z - 1.02);
      box(scene, .68, .44, .02, '#87e2d2', room.x + offset, 1.03, room.z - .97);
      box(scene, .55, .09, .38, '#334257', room.x + offset, .37, room.z + .2);
    }
    cylinder(scene, .26, .2, .5, '#527c62', room.x + 3.2, .3, room.z + 2.15);
    sphere(scene, .6, '#80bf8a', room.x + 3.2, .9, room.z + 2.15);
  }

  const furnitureColors = {desk:'#c6a783', chair:'#a5a0f5', wall:'#667b91',
    screen:'#75cde5', reel:'#f0be79', sign:'#ef9db7'};
  for (const item of data.layout?.objects || []) {
    if (item.type === 'room' || !furnitureColors[item.type]) continue;
    const piece = box(scene, item.width, item.type === 'wall' ? 1.7 : item.type === 'sign' ? .8 : .6,
      item.depth, furnitureColors[item.type], item.x, item.type === 'wall' ? .85 : .35, item.z);
    piece.rotation.y = item.rotation * Math.PI / 180;
  }

  for (let index = 0; index < leisure.length; index++) {
    const place = leisure[index];
    box(scene, 8.2, .1, 6.1, place.color, place.x, .055, place.z);
    box(scene, 7.3, .15, 1.15, desk, place.x, .77, place.z - 1.8);
    box(scene, 7.3, .65, .95, '#5d4353', place.x, .39, place.z - 1.8);
    box(scene, 7.6, .2, .2, dark, place.x, 1.9, place.z - 2.55);
    cylinder(scene, .09, .09, 1, dark, place.x - 3.5, 1.4, place.z - 2.55);
    cylinder(scene, .09, .09, 1, dark, place.x + 3.5, 1.4, place.z - 2.55);
    sign(scene, place.name, place.x, 2.65, place.z - 2.45, 6.2);
    if (index < 3) {
      for (const offset of [-2, 0, 2]) {
        cylinder(scene, .35, .27, .2, '#fff3de', place.x + offset, .98, place.z - 1.65);
        if (index === 0) {
          cylinder(scene, .07, .07, .72, '#4e3c59', place.x + offset + .15, 1.42, place.z - 1.65);
          sphere(scene, .1, '#4e3c59', place.x + offset, 1.09, place.z - 1.65);
        } else {
          sphere(scene, .17, index === 1 ? '#b95648' : '#ddb272', place.x + offset, 1.12, place.z - 1.65);
        }
      }
    } else if (index === 3) {
      sign(scene, 'QUẦY VÉ · XE ĐIỆN ĐỤNG', place.x - 1, 1.3, place.z - 1.15, 4.3);
      box(scene, .8, .8, .6, '#7361ae', place.x - 2.8, 1.15, place.z - 1.8);
    } else {
      box(scene, 2.4, 1.1, .65, '#8b744e', place.x, 1.1, place.z - 1.6);
      cylinder(scene, .67, .67, .08, '#f3c766', place.x, 1.78, place.z - 1.15, 32);
      sign(scene, 'L COIN · NGÂN HÀNG', place.x, 1.72, place.z - 1.05, 2.4);
    }
    for (const offset of (index === 3 ? [] : [-2.2, 1.9])) {
      cylinder(scene, .83, .83, .1, '#f6ebd4', place.x + offset, .47, place.z + 1.15);
      cylinder(scene, .1, .1, .45, dark, place.x + offset, .23, place.z + 1.15);
    }
    const seller = new THREE.Group();
    cylinder(seller, .24, .3, .62, index === 4 ? '#386783' : '#8e557e', 0, .62, 0);
    sphere(seller, .31, '#e9b18b', 0, 1.16, 0);
    sphere(seller, .32, '#343146', 0, 1.4, -.04).scale.y = .42;
    const waving = cylinder(seller, .07, .07, .43, index === 4 ? '#386783' : '#8e557e', .33, .9, 0);
    waving.rotation.z = -.55;
    seller.position.set(place.x + 2.8, .1, place.z - 1.2);
    sign(seller, data.vendors?.[index]?.name || place.name, 0, 2.25, 0, 4.25, 'name');
    scene.add(seller);
    place.seller = { group: seller, arm: waving };
  }
  const bumperArena = createBumperArena(scene, leisure[3].x, leisureZ + 9,
    { box, sphere, cylinder, sign }, reducedMotion);
  for (const x of [-18.7, 18.7]) {
    for (const z of [-10, 0, leisureZ - 5, leisureZ + 4]) {
      cylinder(scene, .34, .28, .5, '#786d68', x, .25, z);
      sphere(scene, .8, '#6ea891', x, 1.14, z);
    }
  }
  return { scene, camera, reducedMotion, renderer, leisureZ, leisure, roomCenters, roomById, roomSignTargets, oval, faceLine, sign, bumperArena };
}
