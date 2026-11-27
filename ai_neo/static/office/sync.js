import { isWorking } from './work-state.js';
// Scene polling and presence heartbeat; the server owns work/economy state.
import { replaceCharacterModel } from '../character-model.js';

export function createLiveSync(office) {
  const { mount } = office;
  let refreshPromise = null;
  function refreshAgents() {
    if (!refreshPromise) refreshPromise = pollAgents().finally(() => { refreshPromise = null; });
    return refreshPromise;
  }
  async function pollAgents() {
    try {
      const response = await fetch(mount.dataset.sceneUrl, { credentials: 'same-origin', signal: AbortSignal.timeout(15000) });
      if (!response.ok) return;
      const latest = await response.json();
      const counts = { staff: latest.agents.length, busy: latest.agents.filter((agent) => isWorking(agent)).length };
      counts.idle = counts.staff - counts.busy;
      for (const element of mount.querySelectorAll('[data-office-count]')) element.textContent = counts[element.dataset.officeCount];
      office.staff.characterAssets = latest.character_assets || [];
      for (const row of document.querySelectorAll('.person-row[data-focus-agent]')) {
        const agent = latest.agents.find(item => item.id === row.dataset.focusAgent);
        if (!agent) continue;
        const label = row.querySelector('.status');
        if (!label) continue;
        label.textContent = agent.work?.label || 'Rảnh';
        label.classList.toggle('busy', isWorking(agent));
        label.classList.toggle('idle', !isWorking(agent));
        label.classList.toggle('processing', agent.work?.status === 'running');
      }
      for (const agent of latest.agents) {
        const character = office.staff.characterById.get(agent.id);
        if (!character) continue;
        const wasBusy = isWorking(character.data);
        const isBusy = isWorking(agent);
        const nextRoom = office.world.roomById.get(agent.department_id);
        const movedRoom = nextRoom && nextRoom.id !== character.room.id;
        const placeChanged = character.data.place !== agent.place || character.data.wallet?.visit?.id !== agent.wallet?.visit?.id;
        const assetChanged = character.data.character_asset_id !== agent.character_asset_id;
        character.data = agent;
        if (character.customModel) character.customModel.mapping = office.staff.characterAssets
          .find(asset => asset.id === agent.character_asset_id)?.animation_map || {};
        if (assetChanged) {
          replaceCharacterModel(character, office.staff.characterAssets.find((asset) => asset.id === agent.character_asset_id), office.staff.raycastTargets)
            .then(() => { if (office.ui.activeCharacter === character) office.ui.assetStatus.textContent = character.assetError || 'Đã áp dụng mẫu nhân vật 3D.'; });
        }
        office.staff.updateNameplate(character);
        if (office.ui.activeCharacter === character) {
          office.profile.renderWallet(character);
          document.getElementById('agent-work-activity').textContent = agent.activity || 'Sẵn sàng nhận việc';
          if (office.ui.dialog.open) office.tasks.loadAgentTasks(character);
        }
        if (nextRoom) character.room = nextRoom;
        character.ring.material.color.set(isBusy ? '#f5bb62' : agent.wallet?.mood === 'buồn' ? '#8ba8de' : '#69e2c9');
        if (character.talking || character.summoning || character.encounterId || character.arrivalPending) continue;
        if (wasBusy !== isBusy || movedRoom && isBusy) {
          if (isBusy) office.walking.routeTo(character, character.room.x + [-2.2, 0, 2.2][character.index % 3], character.room.z + .7);
          else office.walking.chooseLeisure(character, true);
        } else if (!isBusy && placeChanged) {
          office.walking.chooseLeisure(character, true);
        }
      }
      office.world.bumperArena.sync(latest.bumper_cars, office.staff.characters);
      office.rides.updateBumperPanel(latest.bumper_cars, latest.agents);
      for (const character of office.staff.characters) if (!character.talking && !character.encounterId && !character.summoning
          && character.data.wallet?.visit?.kind === 'play') office.walking.chooseLeisure(character, true);
      office.speech.latestDialogues = latest.dialogues || [];
      office.handoffs.sync(latest.handoffs);
      office.walking.stageDialogues();
      office.speech.renderTalk(latest.agents, office.speech.spokenEvents);
      office.speech.syncBubbles(latest.agents);
      office.mail.refreshMailbox();
      if (!office.camera.selection.hidden && office.camera.selection.dataset.agentId) {
        const selected = office.staff.characterById.get(office.camera.selection.dataset.agentId);
        if (selected) office.selection.renderSelection(selected);
      }
    } catch (_) { /* The next poll can recover after a temporary network error. */ }
  }
  setInterval(refreshAgents, 5000);
  document.addEventListener('workspace:change', () => { if (!document.hidden) refreshAgents(); });
  function keepOfficePresent() {
    if (document.hidden) return;
    fetch(`/companies/${mount.dataset.company}/office-presence`, { method: 'POST', credentials: 'same-origin',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ csrf: mount.dataset.csrf }) }).catch(() => {});
  }
  keepOfficePresent();
  setInterval(keepOfficePresent, 15000);
  document.addEventListener('visibilitychange', () => { keepOfficePresent(); if (!document.hidden) refreshAgents(); });
  return { refreshAgents };
}
