import { sendAgentForm } from './api.js';
// Personality, daily memories and compact wallet/health indicators.

export function createProfile(office) {
  const { mount, data } = office;
  async function loadMemory(character, day = '', fillProfile = false) {
    const epoch = ++office.ui.memoryEpoch;
    const status = document.getElementById('agent-memory-status');
    try {
      const response = await fetch(`/companies/${mount.dataset.company}/agents/${character.id}/memory.json${day ? `?date=${encodeURIComponent(day)}` : ''}`, { credentials: 'same-origin' });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (office.ui.activeCharacter !== character || epoch !== office.ui.memoryEpoch) return;
      if (fillProfile || office.ui.personalityForm.querySelector('button').disabled) {
        for (const key of ['name', 'personality', 'interests', 'speaking_style', 'wish']) office.ui.personalityForm.elements[key].value = payload.profile[key];
        for (const key of ['sociability','curiosity','frugality','patience','favorite_place']) office.ui.personalityForm.elements[key].value = payload.profile.traits[key];
        office.ui.personalityForm.querySelector('button').disabled = false;
      }
      office.ui.journalDate.value = payload.date;
      const counts = payload.counts;
      document.getElementById('agent-journal-summary').textContent = `📥 ${counts.assigned} nhận việc · 📝 ${counts.review} bản nháp · ✅ ${counts.approved} được duyệt · 🪙 ${counts.finance} giao dịch · 💬 ${counts.chat} lượt chat`;
      const list = document.getElementById('agent-journal-list'); list.replaceChildren();
      const labels = { assigned: '📥 Nhận việc', approved: '✅ Được duyệt', rejected: '⛔ Từ chối', review: '📝 Bản nháp chờ duyệt', running: '⚙️ Bắt đầu làm', queued: '⏳ Xếp hàng', error: '⚠️ Gặp lỗi', finance: '🪙 Giao dịch', chat: '💬 Khách trao đổi', workflow: '🎬 Quy trình', conversation: '🗣️ Trò chuyện', thought: '💭 Suy nghĩ' };
      for (const entry of payload.events.slice().reverse()) {
        const li = document.createElement('li');
        const title = document.createElement('strong');
        title.textContent = `${new Date(entry.created_at.replace(' ', 'T') + 'Z').toLocaleTimeString('vi-VN', {timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit'})} · ${labels[entry.kind] || entry.kind}`;
        const body = document.createElement('p'); body.textContent = entry.detail;
        li.append(title, body); list.append(li);
      }
      if (!payload.events.length) list.textContent = 'Chưa có hoạt động được ghi nhận trong ngày này.';
      status.textContent = '';
    } catch (error) { if (office.ui.activeCharacter === character && epoch === office.ui.memoryEpoch) status.textContent = `Không tải được nhật ký: ${error.message}`; }
  }
  office.ui.journalDate.addEventListener('change', () => { if (office.ui.activeCharacter) loadMemory(office.ui.activeCharacter, office.ui.journalDate.value); });
  document.getElementById('agent-journal-refresh').addEventListener('click', () => { if (office.ui.activeCharacter) loadMemory(office.ui.activeCharacter, office.ui.journalDate.value); });
  office.ui.personalityForm.addEventListener('submit', async (event) => {
    event.preventDefault(); const character = office.ui.activeCharacter; if (!character) return;
    const button = office.ui.personalityForm.querySelector('button'); button.disabled = true;
    try {
      await sendAgentForm(office.mount, office.ui.personalityForm, `/companies/${mount.dataset.company}/agents/${character.id}/profile`);
      if (office.ui.activeCharacter === character) document.getElementById('agent-memory-status').textContent = 'Đã lưu hồ sơ. Nhân viên dùng tính cách và sở thích này trong các cuộc trò chuyện sau.';
      await office.live.refreshAgents();
    } catch (error) { if (office.ui.activeCharacter === character) document.getElementById('agent-memory-status').textContent = error.message; }
    finally { button.disabled = false; }
  });
  document.getElementById('agent-randomize-profile').addEventListener('click', async (event) => {
    const character = office.ui.activeCharacter;
    if (!character) return;
    const button = event.currentTarget;
    const saveButton = office.ui.personalityForm.querySelector('button');
    button.disabled = saveButton.disabled = true;
    try {
      const response = await fetch(`/companies/${mount.dataset.company}/agents/${character.id}/profile`, {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ csrf: mount.dataset.csrf, profile_action: 'randomize' }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
      await office.live.refreshAgents();
      if (office.ui.activeCharacter === character) {
        await loadMemory(character, '', true);
        document.getElementById('agent-memory-status').textContent = 'Đã tạo và lưu tính cách mới. Tên, công việc và nhật ký được giữ lại.';
      }
    } catch (error) {
      if (office.ui.activeCharacter === character) document.getElementById('agent-memory-status').textContent = error.message;
    } finally { button.disabled = saveButton.disabled = false; }
  });

  function renderWallet(character) {
    document.getElementById('agent-profile-skill').href = `/companies/${mount.dataset.company}/skills#${character.data.department_id}`;
    document.getElementById('agent-dialog-title').textContent = character.data.name;
    const wallet = character.data.wallet || {};
    document.getElementById('agent-dialog-wallet').textContent =
      `🪙 ${wallet.balance ?? 0} xu · Nợ ${wallet.debt ?? 0}/${wallet.loan_limit ?? 0} · Lương ${wallet.salary ?? 30}/việc · Bậc ${wallet.level ?? 1} · ${wallet.mood || 'bình thường'}`;
    document.getElementById('agent-profile-competence').textContent =
      `Công việc: ${character.data.competencies || character.data.role}. Tính cách: ${character.data.personality || 'đang hình thành'}.`;
    document.getElementById('agent-profile-models').textContent =
      `Model phòng ban: ${character.data.model || 'chưa gán'} · Trò chuyện: ${data.social_model?.name || 'qwen3:1.7b'} (${data.social_model?.provider || 'Ollama nội bộ'})`;
    const health = wallet.health ?? Math.max(0, 100 - Math.round((wallet.hunger ?? 35) * .55));
    const mood = wallet.mood || 'bình thường';
    const vitals = [
      ['agent-profile-health-bar', health, `Sức khỏe ${health}/100`],
      ['agent-profile-hunger-bar', wallet.hunger ?? 35, `Mức đói ${wallet.hunger ?? 35}/100`],
      ['agent-profile-mood-bar', wallet.spirit ?? 60, `Tinh thần: ${wallet.spirit ?? 60}/100 · ${mood}`],
    ];
    for (const [id, value, label] of vitals) {
      const bar = document.getElementById(id);
      bar.value = value;
      bar.setAttribute('aria-valuetext', label);
      bar.parentElement.title = label;
    }
    document.getElementById('agent-profile-mood-icon').textContent =
      { vui: '😊', 'bình thường': '😐', buồn: '😢', đói: '🥺' }[mood] || '😐';
    document.getElementById('agent-profile-earned').textContent = `${wallet.earned ?? 0} xu`;
    document.getElementById('agent-profile-debt').textContent = `${wallet.debt ?? 0} xu`;
    const rating = wallet.rating_count ? (wallet.rating_total / wallet.rating_count).toFixed(1) : 'Chưa có';
    document.getElementById('agent-profile-performance').textContent =
      `${wallet.completed ?? 0} việc đã duyệt · Hài lòng ${rating}${wallet.rating_count ? '/5' : ''} · Thâm niên ${wallet.tenure_days ?? 0} ngày`;
    document.getElementById('agent-profile-plan').textContent = character.data.plan || 'Đang xác định';
    document.getElementById('agent-profile-wish').textContent = character.data.wish || 'Đang xác định';
  }
  return { loadMemory, renderWallet };
}
