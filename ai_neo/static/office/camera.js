// Orbit, zoom, picking, responsive sizing and the overview camera.
import * as THREE from '../vendor/three.module.js';

export function createCameraControls(office) {
  const { mount } = office;
  const selection = document.createElement('div');
  selection.className = 'office-selection';
  selection.hidden = true;
  mount.append(selection);
  const overview = document.createElement('button');
  overview.type = 'button'; overview.className = 'office-overview'; overview.textContent = '⌂ Toàn cảnh';
  mount.append(overview);
  const target = new THREE.Vector3(0, 0, 3);
  function overviewDistance() {
    const aspect = mount.clientWidth / Math.max(1, mount.clientHeight);
    return Math.max(47, Math.min(110, 47 * 1.03 / Math.max(.4, aspect)));
  }
  office.camera.yaw = .68;
  office.camera.elevation = .72;
  office.camera.distance = overviewDistance();
  office.camera.autoFit = true;

  function positionCamera() {
    office.world.camera.position.set(target.x + Math.sin(office.camera.yaw) * Math.cos(office.camera.elevation) * office.camera.distance,
      target.y + Math.sin(office.camera.elevation) * office.camera.distance,
      target.z + Math.cos(office.camera.yaw) * Math.cos(office.camera.elevation) * office.camera.distance);
    office.world.camera.lookAt(target);
  }
  positionCamera();
  overview.addEventListener('click', () => {
    office.camera.stopFollowing();
    target.set(0, 0, 3); office.camera.distance = overviewDistance(); office.camera.autoFit = true; office.camera.yaw = .68; office.camera.elevation = .72;
    for (const character of office.staff.characters) character.nameplate.visible = true;
    positionCamera();
  });

  let dragging = false, moved = false, previousX = 0, previousY = 0;
  office.world.renderer.domElement.addEventListener('pointerdown', (event) => {
    dragging = true; moved = false; previousX = event.clientX; previousY = event.clientY;
    office.world.renderer.domElement.setPointerCapture(event.pointerId);
  });
  office.world.renderer.domElement.addEventListener('pointermove', (event) => {
    if (!dragging) return;
    const dx = event.clientX - previousX, dy = event.clientY - previousY;
    if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
    office.camera.yaw -= dx * .006;
    office.camera.elevation = THREE.MathUtils.clamp(office.camera.elevation + dy * .004, .25, 1.25);
    previousX = event.clientX; previousY = event.clientY;
    positionCamera();
  });
  office.world.renderer.domElement.addEventListener('pointerup', (event) => {
    dragging = false;
    if (moved) return;
    const bounds = office.world.renderer.domElement.getBoundingClientRect();
    const pointer = new THREE.Vector2((event.clientX - bounds.left) / bounds.width * 2 - 1,
      -(event.clientY - bounds.top) / bounds.height * 2 + 1);
    const raycaster = new THREE.Raycaster();
    raycaster.setFromCamera(pointer, office.world.camera);
    const hit = raycaster.intersectObjects([...office.staff.raycastTargets, ...office.world.roomSignTargets], false).find((item) => {
      for (let part = item.object; part; part = part.parent) if (!part.visible) return false;
      return true;
    });
    if (hit?.object.userData.agentId) office.selection.focus(hit.object.userData.agentId);
    else if (hit?.object.userData.departmentId) office.selection.summonDepartment(hit.object.userData.departmentId);
  });
  office.world.renderer.domElement.addEventListener('wheel', (event) => {
    event.preventDefault();
    office.camera.distance = THREE.MathUtils.clamp(office.camera.distance + event.deltaY * .035, 9, 120);
    office.camera.autoFit = false;
    positionCamera();
  }, { passive: false });

  const resize = () => {
    const width = mount.clientWidth, height = mount.clientHeight;
    if (!width || !height) return;
    office.world.renderer.setSize(width, height, false);
    office.world.camera.aspect = width / height;
    office.world.camera.updateProjectionMatrix();
    if (office.camera.autoFit) { office.camera.distance = overviewDistance(); positionCamera(); }
  };
  new ResizeObserver(resize).observe(mount);
  const hud = mount.querySelector('.office-hud');
  new ResizeObserver(() => {
    mount.style.setProperty('--office-panel-top', `${hud.offsetTop + hud.offsetHeight + 8}px`);
  }).observe(hud);
  resize();
  office.world.renderer.render(office.world.scene, office.world.camera);
  office.speech.positionBubbles();
  return { selection, target, overviewDistance, positionCamera, resize };
}
