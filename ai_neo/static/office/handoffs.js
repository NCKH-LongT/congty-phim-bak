// Replay approved workflow handoffs once in this browser, independently of AI execution.
export function createHandoffs(office) {
  const key = `liem-office-handoffs:${office.mount.dataset.company}`;
  let seen;
  try { seen = new Set(JSON.parse(localStorage.getItem(key) || '[]')); }
  catch (_) { seen = new Set(); }
  let latest = new Map();
  function remember(id) {
    seen.add(id);
    // Retain only IDs the server can still return; do not drop pending events.
    seen = new Set([...seen].filter((item) => latest.has(item)));
    try { localStorage.setItem(key, JSON.stringify([...seen])); } catch (_) { /* Session dedup still works. */ }
  }
  function sync(events = []) {
    latest = new Map(events.map((event) => [event.id, event]));
    stage();
  }
  function stage() {
    if (document.hidden) return;
    for (const event of latest.values()) {
      const id = `handoff:${event.id}`;
      if (seen.has(event.id) || office.speech.encounters.has(id)) continue;
      const first = office.staff.characterById.get(event.source_agent_id);
      const second = office.staff.characterById.get(event.target_agent_id);
      if (!first || !second || [first, second].some((person) => person.talking || person.summoning
          || person.encounterId || person.arrivalPending || person.bumperVisit || person.bumperExiting)) continue;
      const x = second.room.x, z = second.room.z + .7;
      office.walking.routeTo(first, x - .8, z);
      office.walking.routeTo(second, x + .8, z);
      first.encounterId = second.encounterId = id;
      const lines = [
        { speaker_kind: 'agent', speaker_id: first.id, speaker_name: event.source_name,
          text: `${event.target_name} ơi, phần trước đã được duyệt. Mình bàn giao đầu vào cho “${event.step_name}” nhé.` },
        { speaker_kind: 'agent', speaker_id: second.id, speaker_name: event.target_name,
          text: `Mình đã nhận đầu vào cho “${event.step_name}”. Tiến độ và kết quả được cập nhật trong workflow nhé.` },
      ];
      office.speech.encounters.set(id, { first, second, lines, phase: 'approach',
        createdAt: Date.now() / 1000, nextAt: 0, workflow: true,
        isCurrent: () => latest.has(event.id), onComplete: () => remember(event.id) });
    }
  }
  return { sync, stage };
}
