// Bumper car panel and its camera shortcut.
import { installBumperPanel } from '../bumper-cars.js';

export function createRides(office) {
  const { mount, data } = office;
  const updateBumperPanel = installBumperPanel(mount, () => {
    office.camera.stopFollowing();
    office.dock.closeDock();
    office.camera.target.set(office.world.leisure[3].x, .3, office.world.leisureZ + 6);
    office.camera.distance = Math.max(23, 23 * .95 / (mount.clientWidth / mount.clientHeight));
    office.camera.yaw = .2; office.camera.elevation = .9; office.camera.autoFit = false; office.camera.positionCamera();
    for (const character of office.staff.characters) character.nameplate.visible = true;
  }, office.live.refreshAgents);
  updateBumperPanel(data.bumper_cars, data.agents);
  return { updateBumperPanel };
}
