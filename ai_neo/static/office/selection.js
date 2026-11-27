import { isWorking } from './work-state.js';
// Select employees, summon departments and open linked work.


export function createSelection(office) {
  const { mount } = office;
  office.selection.summonedCharacter = null;
  function cancelSummon() {
    if (!office.selection.summonedCharacter) return;
    const character = office.selection.summonedCharacter;
    office.selection.summonedCharacter = null;
    character.summoning = false;
    if (isWorking(character.data)) office.walking.routeTo(character, character.room.x + [-2.2, 0, 2.2][character.index % 3], character.room.z + .7);
    else office.walking.chooseLeisure(character, true);
  }
  function focus(id, task = null) {
    const character = office.staff.characterById.get(id);
    if (!character) return;
    cancelSummon();
    office.camera.target.set(character.group.position.x, .5, character.group.position.z);
    office.camera.distance = 12.5;
    office.camera.autoFit = false;
    office.camera.positionCamera();
    for (const item of office.staff.characters) {
      item.ring.material.color.set(item.id === id ? '#fff184' : (isWorking(item.data) ? '#f5bb62' : '#69e2c9'));
      item.nameplate.visible = item.id === id;
    }
    renderSelection(character);
    office.chat.openDialog(character, task);
  }
  async function summonDepartment(id) {
    const room = office.world.roomById.get(id);
    if (!room) return;
    office.camera.stopFollowing();
    office.dock.closeDock();
    if (office.ui.dialog.open) {
      const previous = office.ui.activeCharacter;
      office.ui.activeCharacter = null;
      office.chat.skipNextDialogClose = true;
      office.ui.dialog.close();
      if (previous) {
        previous.talking = false;
        if (isWorking(previous.data)) office.walking.routeTo(previous, previous.room.x + [-2.2, 0, 2.2][previous.index % 3], previous.room.z + .7);
        else office.walking.chooseLeisure(previous, true);
      }
    }
    cancelSummon();
    const members = office.staff.characters.filter((character) => character.data.department_id === id);
    const character = members.find((member) => member.data.role === 'Quản lý phòng ban')
      || members.find((member) => /quản lý|trưởng phòng/i.test(member.data.role)) || members[0];
    office.camera.selection.dataset.agentId = '';
    office.camera.selection.hidden = false;
    if (!character) {
      office.camera.selection.textContent = `Phòng ${room.name} chưa có nhân sự để trao đổi công việc.`;
      return;
    }
    if (character.data.wallet?.visit?.kind === 'play') {
      office.camera.selection.textContent = `Đang gọi ${character.data.name} rời khu chơi…`;
      try {
        const response = await fetch(`/companies/${mount.dataset.company}/bumper-cars/leave`, {
          method:'POST', credentials:'same-origin', headers:{'Content-Type':'application/x-www-form-urlencoded'},
          body:new URLSearchParams({csrf:mount.dataset.csrf,agent_id:character.id}),
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        await office.live.refreshAgents();
      } catch (error) { office.camera.selection.textContent = `Chưa gọi được nhân viên: ${error.message}`; return; }
    }
    const destinationX = room.x + [-2.2, 0, 2.2][character.index % 3];
    const destinationZ = room.z + .7;
    if (Math.hypot(character.group.position.x - destinationX, character.group.position.z - destinationZ) < .4) {
      focus(character.id);
      return;
    }
    office.camera.selection.textContent = `Đang gọi ${character.data.name} về bàn làm việc của phòng ${room.name}…`;
    office.camera.target.set(0, 0, 3);
    office.camera.distance = office.camera.overviewDistance();
    office.camera.autoFit = true;
    office.camera.positionCamera();
    character.summoning = true;
    office.selection.summonedCharacter = character;
    if (!character.bumperExiting) office.walking.routeTo(character, destinationX, destinationZ);
    if (!character.route.length) {
      office.selection.summonedCharacter = null;
      character.summoning = false;
      focus(character.id);
    }
  }
  function renderSelection(character) {
    office.camera.selection.dataset.agentId = character.id;
    office.camera.selection.replaceChildren();
    const title = document.createElement('strong');
    title.textContent = `${character.data.name} · ${character.data.role}`;
    const status = document.createElement('span');
    status.textContent = character.data.task || 'Đang nghỉ / khám phá';
    office.camera.selection.append(title, status);
    if (character.data.activity) {
      const activity = document.createElement('span');
      activity.textContent = `Hoạt động: ${character.data.activity}`;
      office.camera.selection.append(activity);
    }
    if (character.data.personality) {
      const personality = document.createElement('span');
      personality.textContent = `Tính cách: ${character.data.personality}`;
      office.camera.selection.append(personality);
    }
    if (character.data.speech) {
      const speech = document.createElement('em');
      speech.textContent = `“${character.data.speech}”`;
      office.camera.selection.append(speech);
    }
    const wallet = character.data.wallet || {};
    const finance = document.createElement('span');
    finance.textContent = `🪙 ${wallet.balance ?? 0} xu · Nợ ${wallet.debt ?? 0} · Lương ${wallet.salary ?? 30}/việc · ${wallet.mood || 'bình thường'}`;
    office.camera.selection.append(finance);
    office.camera.selection.hidden = false;
  }
  document.querySelectorAll('[data-focus-agent]').forEach((button) => button.addEventListener('click', () => focus(button.dataset.focusAgent)));
  const chatLink = new URLSearchParams(location.search);
  const linkedCharacter = office.staff.characterById.get(chatLink.get('agent'));
  if (linkedCharacter) focus(linkedCharacter.id, chatLink.get('task'));
  document.querySelectorAll('[data-focus-department]').forEach((button) => button.addEventListener('click', () => {
    mount.scrollIntoView({ behavior: office.world.reducedMotion ? 'instant' : 'smooth', block: 'center' });
    summonDepartment(button.dataset.focusDepartment);
  }));
  return { focus, summonDepartment, renderSelection };
}
