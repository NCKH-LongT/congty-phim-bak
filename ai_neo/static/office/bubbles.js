import { isWorking } from './work-state.js';
// Speech bubbles and the visible conversation feed.
import * as THREE from '../vendor/three.module.js';

export function createBubbles(office) {
  const { mount, data } = office;
  const bubbleLayer = document.createElement('div');
  bubbleLayer.className = 'office-bubbles';
  bubbleLayer.setAttribute('aria-label', 'Lời thoại trong văn phòng');
  mount.append(bubbleLayer);
  office.speech.latestDialogues = data.dialogues || [];
  office.speech.activeBubbles = [];
  const encounters = new Map();
  const playedTurns = new Set();
  office.speech.spokenEvents = [];
  const bubblePoint = new THREE.Vector3();
  function syncBubbles(agents = office.staff.characters.map((character) => character.data)) {
    const now = Date.now() / 1000;
    const pendingIds = new Set(office.staff.characters.filter((character) => character.pendingReply)
      .map((character) => character.id));
    office.speech.spokenEvents = office.speech.spokenEvents.filter((item) => now - item.created_at < item.duration);
    const events = office.speech.spokenEvents.filter((item) => item.speaker_kind !== 'agent'
      || !pendingIds.has(item.speaker_id)).slice(-4);
    const speakingIds = new Set(events.filter((item) => item.speaker_kind === 'agent')
      .map((item) => item.speaker_id));
    const solo = agents.filter((agent) => agent.speech && now - agent.spoken_at < 25
      && !pendingIds.has(agent.id)
      && !office.staff.characterById.get(agent.id)?.encounterId && !office.staff.characterById.get(agent.id)?.arrivalPending
      && !Number.isInteger(office.staff.characterById.get(agent.id)?.place)
      && !office.staff.characterById.get(agent.id)?.route.length
      && !speakingIds.has(agent.id)).sort((a, b) => b.spoken_at - a.spoken_at).slice(0, 2)
      .map((agent) => ({ speaker_kind: 'agent', speaker_id: agent.id,
        speaker_name: agent.name, text: agent.speech, created_at: agent.spoken_at,
        thought: !isWorking(agent) }));
    bubbleLayer.replaceChildren();
    office.speech.activeBubbles = [];
    const pending = office.staff.characters.filter((character) => character.pendingReply)
      .map((character) => ({ speaker_kind: 'agent', speaker_id: character.id,
        speaker_name: character.data.name, text: '...', created_at: now, pending: true }));
    for (const event of [...events, ...solo, ...pending]) {
      const anchor = event.speaker_kind === 'vendor'
        ? office.world.leisure[Number(event.speaker_id)]?.seller?.group
        : office.staff.characterById.get(event.speaker_id)?.group;
      if (!anchor) continue;
      const bubble = document.createElement('div');
      bubble.className = `office-bubble ${event.speaker_kind === 'vendor' ? 'vendor' : ''} ${event.pending ? 'pending' : ''} ${event.thought ? 'thought' : ''}`;
      const title = document.createElement('strong'); title.textContent = `${event.thought ? '💭 ' : ''}${event.speaker_name}`;
      const line = document.createElement('span'); line.textContent = event.text;
      bubble.append(title, line);
      bubbleLayer.append(bubble);
      office.speech.activeBubbles.push({ bubble, anchor, at: event.created_at,
        duration: event.pending ? 3600 : event.duration || 25 });
    }
  }
  function positionBubbles() {
    const width = mount.clientWidth, height = mount.clientHeight;
    const placed = [];
    for (const item of office.speech.activeBubbles) {
      if (Date.now() / 1000 - item.at > item.duration) { item.bubble.hidden = true; continue; }
      item.anchor.getWorldPosition(bubblePoint);
      bubblePoint.y += 3.1;
      bubblePoint.project(office.world.camera);
      if (bubblePoint.z < -1 || bubblePoint.z > 1 || Math.abs(bubblePoint.x) > 1.3) {
        item.bubble.hidden = true; continue;
      }
      const x = Math.max(70, Math.min(width - 70, (bubblePoint.x + 1) * width / 2));
      let y = Math.max(185, (1 - bubblePoint.y) * height / 2);
      while (placed.some((point) => Math.abs(point.x - x) < 155 && Math.abs(point.y - y) < 70)) y += 72;
      if (y > height - 16) { item.bubble.hidden = true; continue; }
      placed.push({ x, y });
      item.bubble.hidden = false;
      item.bubble.style.left = `${x}px`;
      item.bubble.style.top = `${y}px`;
    }
  }
  syncBubbles(data.agents);

  const talkList = document.querySelector('#office-talk-list');
  function renderTalk(agents, dialogues = []) {
    if (!talkList) return;
    const speaking = [
      ...agents.filter((agent) => agent.speech).map((agent) => ({
        name: agent.name, speech: agent.speech, spoken_at: agent.spoken_at,
      })),
      ...dialogues.map((item) => ({
        name: item.speaker_name, speech: item.text, spoken_at: item.created_at,
      })),
    ].sort((a, b) => b.spoken_at - a.spoken_at).slice(0, 6);
    talkList.replaceChildren();
    for (const agent of speaking) {
      const line = document.createElement('span');
      line.textContent = `${agent.name}: “${agent.speech}”`;
      talkList.append(line);
    }
    if (!speaking.length) {
      const line = document.createElement('span');
      line.textContent = 'Model nội bộ đang chuẩn bị lời thoại…';
      talkList.append(line);
    }
  }
  renderTalk(data.agents, office.speech.spokenEvents);
  return { encounters, playedTurns, syncBubbles, positionBubbles, renderTalk };
}
