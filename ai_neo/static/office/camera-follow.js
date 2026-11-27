// Follow independently of the chat dialog so the employee can keep moving.
import * as THREE from '../vendor/three.module.js';

export function createCameraFollow(office) {
  const followButton = document.getElementById('agent-camera-follow');
  const banner = document.createElement('div');
  banner.className = 'office-follow';
  banner.hidden = true;
  const label = document.createElement('span');
  label.setAttribute('role', 'status');
  const stop = document.createElement('button');
  stop.type = 'button';
  stop.className = 'secondary-button';
  stop.textContent = 'Dừng theo dõi';
  banner.append(label, stop);
  office.mount.append(banner);
  let followedId = null;
  const destination = new THREE.Vector3();

  function stopFollowing() {
    followedId = null;
    banner.hidden = true;
    office.mount.classList.remove('is-following');
  }

  function updateFollow(delta) {
    if (!followedId) return;
    const character = office.staff.characterById.get(followedId);
    if (!character || !character.group.parent || !character.group.visible) {
      stopFollowing();
      return;
    }
    character.group.getWorldPosition(destination);
    destination.y += .8;
    // Exponential smoothing is independent of frame rate, including ride motion.
    const blend = office.world.reducedMotion ? 1 : 1 - Math.exp(-8 * delta);
    office.camera.target.lerp(destination, blend);
    office.camera.positionCamera();
    const text = `Đang theo dõi: ${character.data.name}`;
    if (label.textContent !== text) label.textContent = text;
  }

  followButton.addEventListener('click', () => {
    const character = office.ui.activeCharacter;
    if (!character) return;
    followedId = character.id;
    office.mount.classList.add('is-following');
    office.camera.autoFit = false;
    office.camera.distance = 12.5;
    character.group.getWorldPosition(office.camera.target);
    office.camera.target.y += .8;
    banner.hidden = false;
    updateFollow(0);
    // The existing close handler saves drafts and resumes work/leisure movement.
    office.ui.dialog.close();
    stop.focus({ preventScroll: true });
  });
  stop.addEventListener('click', () => {
    stopFollowing();
    office.mount.querySelector('.office-overview').focus({ preventScroll: true });
  });
  return { updateFollow, stopFollowing };
}
