import { isWorking } from './work-state.js';
// Room paths, shop arrivals and nearby conversation encounters.


export function createNavigation(office) {
  const { mount } = office;
  function routeTo(character, x, z) {
    const { group } = character;
    const currentZ = group.position.z;
    // The central corridor links every room to the leisure street.
    const route = [];
    const nearby = Math.abs(group.position.x - x) < 5.5 && Math.abs(currentZ - z) < 5;
    if (!nearby) {
      if (currentZ >= office.world.leisureZ - 3 && z >= office.world.leisureZ - 3) {
        route.push({ x: group.position.x, z: office.world.leisureZ + 3.5 }, { x, z: office.world.leisureZ + 3.5 });
      } else {
        if (Math.abs(currentZ) > 1.8) route.push({ x: group.position.x, z: 0 });
        route.push({ x, z: 0 });
      }
    }
    route.push({ x, z });
    character.route = route;
    character.destination = { x, z };
    if (office.world.reducedMotion) {
      group.position.set(x, .1, z);
      character.route = [];
    }
  }
  function chooseLeisure(character, preferred = false) {
    if (character.bumperVisit || character.bumperExiting) return;
    if (isWorking(character.data)) {
      character.place = null;
      routeTo(character, character.room.x + [-2.2, 0, 2.2][character.index % 3], character.room.z + .7);
      return;
    }
    // The backend owns destinations; visual random walks used to disagree with the dialogue worker.
    const next = character.data.wallet?.visit?.place ?? character.data.place;
    if (!Number.isInteger(next) || next < 0 || next >= office.world.leisure.length) {
      character.place = null;
      routeTo(character, character.room.x + [-2.2, 0, 2.2][character.index % 3], character.room.z + .7);
      return;
    }
    const key = `${next}:${character.data.wallet?.visit?.id || ''}`;
    if (next === 3 && character.data.wallet?.visit?.kind === 'play') {
      character.place = 3;
      const point = office.world.bumperArena.queuePoint(character);
      if (!character.destination || Math.hypot(character.destination.x-point.x, character.destination.z-point.z)>.2) routeTo(character,point.x,point.z);
      return;
    }
    if (character.place === next && character.arrivedKey === key) return;
    if (character.place !== next) character.arrivedKey = null;
    character.place = next;
    const place = office.world.leisure[next];
    routeTo(character, place.seller.group.position.x + (character.index % 3 - 1) * .5, place.z + 1.05);
    if (office.world.reducedMotion) {
      character.group.position.set(character.destination.x, .1, character.destination.z);
      character.route = [];
    }
  }
  for (const character of office.staff.characters) {
    if (isWorking(character.data)) routeTo(character, character.room.x + [-2.2, 0, 2.2][character.index % 3], character.room.z + .7);
    else chooseLeisure(character, true);
  }
  async function arriveAtShop(character) {
    const place = character.place;
    if (character.group.position.distanceTo(office.world.leisure[place].seller.group.position) > 2.8) return;
    const visitId = character.data.wallet?.visit?.id || '';
    const key = `${place}:${visitId}`;
    if (character.arrivedKey === key || character.arrivalPending) return;
    if (office.world.leisure[place].arrivalPending || [...office.speech.encounters.values()].some((item) => item.vendor === office.world.leisure[place])) return;
    character.arrivalPending = true;
    office.world.leisure[place].arrivalPending = true;
    try {
      const response = await fetch(`/companies/${mount.dataset.company}/agents/${character.id}/arrive`, {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ csrf: mount.dataset.csrf, place, visit_id: visitId }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const result = await response.json();
      character.arrivedKey = key;
      const lines = result.lines || [];
      if (lines.length === 2 && !office.speech.playedTurns.has(lines[0].turn_id) && !character.talking && !isWorking(character.data)) {
        character.encounterId = lines[0].turn_id;
        office.speech.encounters.set(lines[0].turn_id, { lines, first: character, second: null, vendor: office.world.leisure[place],
          phase: 'approach', createdAt: Date.now() / 1000, nextAt: 0 });
      }
      await office.live.refreshAgents();
    } catch (_) {
      character.arrivalRetryAt = Date.now() + 10000;
    } finally {
      character.arrivalPending = false;
      office.world.leisure[place].arrivalPending = false;
    }
  }
  function stageDialogues() {
    const now = Date.now() / 1000;
    const turns = new Map();
    for (const line of office.speech.latestDialogues) {
      if (!line.turn_id || now - line.created_at > 60) continue;
      if (!turns.has(line.turn_id)) turns.set(line.turn_id, []);
      turns.get(line.turn_id).push(line);
    }
    for (const [id, lines] of turns) {
      if (lines.length !== 2 || office.speech.encounters.has(id) || office.speech.playedTurns.has(id)) continue;
      const first = office.staff.characterById.get(lines[0].speaker_id);
      const second = lines[1].speaker_kind === 'agent' ? office.staff.characterById.get(lines[1].speaker_id) : null;
      const vendor = lines[1].speaker_kind === 'vendor' ? office.world.leisure[Number(lines[1].speaker_id)] : null;
      if (vendor && (vendor.arrivalPending || [...office.speech.encounters.values()].some((item) => item.vendor === vendor))) continue;
      if (!first || !second && !vendor || isWorking(first.data) || first.talking || first.summoning || first.encounterId || first.arrivalPending
          || first.data.wallet?.visit || vendor && Number(lines[1].speaker_id) !== first.data.place
          || second && (isWorking(second.data) || second.talking || second.summoning || second.encounterId)) continue;
      if (vendor) {
        first.place = Number(lines[1].speaker_id);
        routeTo(first, vendor.seller.group.position.x, vendor.z + 1.15);
      } else {
        const samePlace = first.data.place !== null && first.data.place === second.data.place
          && first.data.place >= 0 && first.data.place < office.world.leisure.length;
        const meeting = samePlace ? office.world.leisure[first.data.place] : first.room;
        const x = meeting.x, z = samePlace ? meeting.z + 1.35 : meeting.z + 1;
        routeTo(first, x - .7, z);
        routeTo(second, x + .7, z);
      }
      first.encounterId = id;
      if (second) second.encounterId = id;
      office.speech.encounters.set(id, { lines, first, second, vendor, phase: 'approach', createdAt: now, nextAt: 0 });
    }
  }
  function updateEncounters() {
    const now = Date.now() / 1000;
    for (const [id, encounter] of office.speech.encounters) {
      const { first, second, vendor, lines } = encounter;
      if (now - encounter.createdAt > 150 || encounter.isCurrent && !encounter.isCurrent()
          || first.talking || first.summoning || !encounter.workflow && isWorking(first.data) || first.bumperVisit
          || second && (second.talking || second.summoning || second.bumperVisit || !encounter.workflow && isWorking(second.data))) {
        first.encounterId = null;
        if (second) second.encounterId = null;
        office.speech.encounters.delete(id);
        if (!encounter.workflow) office.speech.playedTurns.add(id);
        if (!first.talking && !first.summoning) chooseLeisure(first, true);
        if (second && !second.talking && !second.summoning) chooseLeisure(second, true);
        office.speech.spokenEvents = office.speech.spokenEvents.filter((line) => !lines.includes(line) && line.turn_id !== id);
        office.speech.syncBubbles();
        continue;
      }
      const other = second?.group || vendor?.seller.group;
      if (encounter.phase === 'approach') {
        if (first.route.length || second?.route.length || !other
            || first.group.position.distanceTo(other.position) > (vendor ? 2.8 : 2.2)) continue;
        encounter.phase = 'first';
        const duration = Math.min(8, Math.max(4.5, lines[0].text.length / 14));
        office.speech.spokenEvents.push({ ...lines[0], turn_id: id, created_at: now, duration });
        encounter.nextAt = now + duration;
        office.speech.syncBubbles();
        office.speech.renderTalk(office.staff.characters.map((character) => character.data), office.speech.spokenEvents);
      } else if (encounter.phase === 'first' && now >= encounter.nextAt) {
        encounter.phase = 'reply';
        const duration = Math.min(8, Math.max(4.5, lines[1].text.length / 14));
        office.speech.spokenEvents.push({ ...lines[1], turn_id: id, created_at: now, duration });
        encounter.nextAt = now + duration;
        office.speech.syncBubbles();
        office.speech.renderTalk(office.staff.characters.map((character) => character.data), office.speech.spokenEvents);
      } else if (encounter.phase === 'reply' && now >= encounter.nextAt) {
        if (vendor && !first.data.wallet?.visit) first.arrivedKey = `${first.place}:`;
        first.encounterId = null;
        first.dwell = 10;
        if (second) { second.encounterId = null; second.dwell = 10; }
        office.speech.encounters.delete(id);
        office.speech.playedTurns.add(id);
        encounter.onComplete?.();
        chooseLeisure(first, true);
        if (second) chooseLeisure(second, true);
        office.speech.syncBubbles();
      }
    }
  }
  stageDialogues();
  return { routeTo, chooseLeisure, arriveAtShop, stageDialogues, updateEncounters };
}
