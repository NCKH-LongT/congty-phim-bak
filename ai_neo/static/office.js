import { createScene } from './office/scene.js';
import { createCharacters } from './office/characters.js';
import { createBubbles } from './office/bubbles.js';
import { createNavigation } from './office/navigation.js';
import { createDialogState } from './office/dialog-state.js';
import { createCameraControls } from './office/camera.js';
import { createCameraFollow } from './office/camera-follow.js';
import { createTaskPanel } from './office/tasks.js';
import { createWorkResults } from './office/work-results.js';
import { createAvatarPanel } from './office/avatars.js';
import { createChat } from './office/chat.js';
import { createProfile } from './office/profile.js';
import { createMailbox } from './office/mailbox.js';
import { createDock } from './office/dock.js';
import { createLiveSync } from './office/sync.js';
import { createRides } from './office/rides.js';
import { createSelection } from './office/selection.js';
import { startAnimation } from './office/animation.js';
import { createHandoffs } from './office/handoffs.js';

const mount = document.getElementById('neo-office');
if (mount) startOffice().catch((error) => {
  const loading = mount.querySelector('.office-loading') || document.createElement('div');
  loading.className = 'office-loading';
  loading.textContent = `Không thể mở văn phòng 3D: ${error.message}`;
  if (!loading.isConnected) mount.append(loading);
});

async function startOffice() {
  const response = await fetch(mount.dataset.sceneUrl, { credentials: 'same-origin' });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const data = await response.json();
  // Controllers share explicit state; callbacks are resolved when the user acts.
  const office = { mount, data,
    world: {}, staff: {}, speech: {}, walking: {}, handoffs: {}, ui: {}, camera: {}, tasks: {}, avatars: {}, chat: {}, profile: {}, mail: {}, dock: {}, live: {}, rides: {}, selection: {}, animation: {}
  };
  Object.assign(office.world, createScene(office));
  Object.assign(office.staff, createCharacters(office));
  Object.assign(office.speech, createBubbles(office));
  Object.assign(office.walking, createNavigation(office));
  Object.assign(office.handoffs, createHandoffs(office));
  Object.assign(office.ui, createDialogState(office));
  Object.assign(office.camera, createCameraControls(office));
  Object.assign(office.camera, createCameraFollow(office));
  Object.assign(office.tasks, createTaskPanel(office));
  office.results = createWorkResults(office);
  Object.assign(office.avatars, createAvatarPanel(office));
  Object.assign(office.chat, createChat(office));
  Object.assign(office.profile, createProfile(office));
  Object.assign(office.mail, createMailbox(office));
  Object.assign(office.dock, createDock(office));
  function openLinkedMailbox() {
    if (window.location.hash === '#mailbox' && office.dock.dock.hidden) office.dock.openTab('mail');
  }
  openLinkedMailbox();
  window.addEventListener('hashchange', openLinkedMailbox);
  document.querySelectorAll('a[href$="#mailbox"]').forEach((link) => link.addEventListener('click', (event) => {
    if (new URL(link.href).pathname !== window.location.pathname ||
        event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    window.history.replaceState(null, '', link.href);
    if (office.dock.dock.hidden) office.dock.openTab('mail');
  }));
  Object.assign(office.live, createLiveSync(office));
  Object.assign(office.rides, createRides(office));
  Object.assign(office.selection, createSelection(office));
  office.handoffs.sync(data.handoffs);
  Object.assign(office.animation, startAnimation(office));
}
