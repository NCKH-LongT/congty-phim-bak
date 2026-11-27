import { isWorking } from './work-state.js';
import { sendAgentForm } from './api.js';
import { followChat } from './chat-requests.js';
// Persistent chat, typing feedback and employee dialog lifecycle.

export function createChat(office) {
  const { mount } = office;
  function chatLine(author, message, own = false) {
    const line = document.createElement('div');
    line.className = `agent-chat-line ${own ? 'own' : 'neo'}`;
    const label = document.createElement('strong'); label.textContent = author;
    const body = document.createElement('p'); body.textContent = message;
    line.append(label, body); office.ui.chatLog.append(line);
    office.ui.chatLog.scrollTop = office.ui.chatLog.scrollHeight;
    return line;
  }
  function chatActions(line, actions = []) {
    for (const action of actions) {
      const link = document.createElement('a');
      link.className = 'agent-chat-task';
      link.href = `/companies/${mount.dataset.company}?agent=${encodeURIComponent(action.agent_id)}&task=${encodeURIComponent(action.task_id)}`;
      link.textContent = `📋 ${action.name} · ${action.title} → Xem công việc`;
      link.addEventListener('click', (event) => {
        if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const target = office.staff.characterById.get(action.agent_id);
        if (target) { event.preventDefault(); openDialog(target, action.task_id); }
      });
      line.append(link);
    }
  }
  async function loadChat(character, before = null) {
    const epoch = ++office.ui.chatEpoch;
    if (!before) office.ui.chatForm.querySelector('button').disabled = true;
    office.ui.olderChats.disabled = true;
    try {
      const response = await fetch(`/companies/${mount.dataset.company}/agents/${character.id}/chat.json${before ? `?before=${before}` : ''}`, { credentials: 'same-origin', signal: AbortSignal.timeout(15000) });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (office.ui.activeCharacter !== character || epoch !== office.ui.chatEpoch) return;
      const previous = before ? Array.from(office.ui.chatLog.childNodes) : [];
      const height = office.ui.chatLog.scrollHeight;
      office.ui.chatLog.replaceChildren();
      for (const item of payload.history) {
        chatLine('Bạn', item.question, true);
        const line = chatLine(character.data.name, item.answer);
        chatActions(line, item.actions);
        const when = document.createElement('time');
        when.textContent = new Date(item.created_at.replace(' ', 'T') + 'Z').toLocaleString('vi-VN');
        line.append(when);
      }
      if (before) {
        office.ui.chatLog.append(...previous);
        office.ui.chatLog.scrollTop = office.ui.chatLog.scrollHeight - height;
      } else {
        for (const item of payload.pending.reverse()) {
          const line = chatLine('Bạn · chưa có phản hồi', item.question, true);
          const waiting = ['queued', 'pending'].includes(item.status);
          const retry = document.createElement('button'); retry.type = 'button'; retry.className = 'secondary-button';
          retry.textContent = waiting ? 'Đang xử lý · tiếp tục theo dõi' : 'Thử lại tin nhắn này';
          retry.addEventListener('click', () => {
            if (character.pendingReply) return;
            retry.disabled = true;
            sendChat(character, item.question, item.request_id, waiting);
          });
          line.append(retry);
          if (item.error) {
            const detail = document.createElement('small'); detail.textContent = item.error; line.append(detail);
          }
          if (waiting) {
            if (!character.pendingReply) sendChat(character, item.question, item.request_id, true);
            else typingLine(character.data.name);
          }
        }
        if (!payload.history.length && !payload.pending.length) chatLine(character.data.name, 'Mình sẵn sàng trao đổi. Bạn có thể giao việc ngay trong cuộc trò chuyện này.');
        office.ui.chatLog.scrollTop = office.ui.chatLog.scrollHeight;
      }
      office.ui.chatCursor = payload.before;
      office.ui.olderChats.hidden = !office.ui.chatCursor;
    } catch (error) {
      if (office.ui.activeCharacter === character && epoch === office.ui.chatEpoch) office.ui.dialogStatus.textContent = `Không tải được lịch sử: ${error.message}`;
    } finally {
      if (epoch === office.ui.chatEpoch) {
        office.ui.olderChats.disabled = false;
        office.ui.chatForm.querySelector('button').disabled = Boolean(office.ui.activeCharacter?.pendingReply);
      }
    }
  }
  office.ui.olderChats.addEventListener('click', () => { if (office.ui.activeCharacter && office.ui.chatCursor) loadChat(office.ui.activeCharacter, office.ui.chatCursor); });
  document.getElementById('agent-chat-refresh').addEventListener('click', () => { if (office.ui.activeCharacter) loadChat(office.ui.activeCharacter); });

  function typingLine(author) {
    const line = document.createElement('div');
    line.className = 'agent-chat-line typing';
    line.setAttribute('role', 'status');
    line.setAttribute('aria-label', `${author} đang trả lời`);
    const label = document.createElement('strong'); label.textContent = author;
    const dots = document.createElement('span'); dots.className = 'typing-dots';
    dots.setAttribute('aria-hidden', 'true');
    for (let index = 0; index < 3; index++) {
      const dot = document.createElement('span'); dot.textContent = '.'; dots.append(dot);
    }
    line.append(label, dots); office.ui.chatLog.append(line);
    office.ui.chatLog.scrollTop = office.ui.chatLog.scrollHeight;
    return line;
  }

  async function openDialog(character, taskId = null) {
    office.camera.stopFollowing();
    office.dock.closeDock();
    if (office.ui.activeCharacter) office.ui.chatDrafts.set(office.ui.activeCharacter.id, office.ui.chatForm.elements.message.value);
    if (office.ui.activeCharacter && office.ui.activeCharacter !== character) office.ui.activeCharacter.talking = false;
    office.ui.activeCharacter = character;
    office.ui.chatForm.elements.message.value = office.ui.chatDrafts.get(character.id) || '';
    office.ui.personalityForm.reset(); office.ui.personalityForm.querySelector('button').disabled = true;
    office.ui.olderChats.hidden = true; office.ui.chatCursor = null;
    character.talking = true;
    character.route = [];
    character.group.rotation.y = Math.atan2(office.world.camera.position.x - character.group.position.x,
      office.world.camera.position.z - character.group.position.z);
    document.getElementById('agent-dialog-title').textContent = character.data.name;
    document.getElementById('agent-dialog-detail').textContent =
      `🏢 Phòng ban: ${character.data.department || 'Chưa có'} · 💼 Chức vụ: ${character.data.role}`;
    office.profile.renderWallet(character);
    office.avatars.renderAssetOptions(character);
    office.ui.chatLog.replaceChildren();
    chatLine(character.data.name, 'Xin chào! Tôi có thể trao đổi về công việc và nhận nhiệm vụ tại đây.');
    office.ui.dialogStatus.textContent = '';
    office.camera.selection.hidden = true;
    if (!office.ui.dialog.open) office.ui.dialog.show();
    office.ui.focusedWorkId = taskId;
    office.ui.workSnapshot = '';
    document.getElementById('agent-work-list').replaceChildren();
    document.getElementById('agent-work-activity').textContent = character.data.activity || 'Sẵn sàng nhận việc';
    office.tasks.loadAgentTasks(character);
    office.ui.dialog.scrollTop = 0;
    office.profile.loadMemory(character, '', true);
    await loadChat(character);
  }
  office.chat.skipNextDialogClose = false;
  document.getElementById('agent-dialog-close').addEventListener('click', () => office.ui.dialog.close());
  office.ui.dialog.addEventListener('close', () => {
    if (office.chat.skipNextDialogClose) { office.chat.skipNextDialogClose = false; return; }
    if (office.ui.dialog.open) return; // Ignore an older queued close event after a rapid reopen.
    if (office.ui.activeCharacter) {
      office.ui.chatDrafts.set(office.ui.activeCharacter.id, office.ui.chatForm.elements.message.value);
      office.ui.activeCharacter.talking = false;
      if (isWorking(office.ui.activeCharacter.data)) office.walking.routeTo(office.ui.activeCharacter, office.ui.activeCharacter.room.x,
        office.ui.activeCharacter.room.z + .7);
      else office.walking.chooseLeisure(office.ui.activeCharacter, true);
    }
    office.ui.activeCharacter = null;
    office.ui.chatEpoch++; office.ui.memoryEpoch++;
    office.camera.selection.hidden = !office.dock.dock.hidden || !office.camera.selection.dataset.agentId;
  });

  async function sendChat(character, message, requestId, resume = false) {
    if (character.pendingReply) return;
    const button = office.ui.chatForm.querySelector('button'); button.disabled = true;
    const typing = typingLine(character.data.name);
    character.pendingReply = true;
    office.speech.syncBubbles();
    office.ui.dialogStatus.textContent = `${character.data.name} đang trả lời…`;
    try {
      const result = await followChat(`/companies/${mount.dataset.company}/agents/${character.id}`, requestId, {
        message, csrf: mount.dataset.csrf, resume,
        onProgress: (_state, text) => {
          if (office.ui.activeCharacter === character) office.ui.dialogStatus.textContent = text;
        },
      });
      if (office.ui.activeCharacter === character) {
        await loadChat(character);
        if (office.ui.activeCharacter === character) await office.profile.loadMemory(character, office.ui.journalDate.value);
        if (office.ui.activeCharacter === character) office.ui.dialogStatus.textContent = result.actions?.length ? 'Đã giao việc từ chat. Mở thẻ công việc để theo dõi.' : '';
        if (result.actions?.length) { await office.live.refreshAgents(); await office.tasks.loadAgentTasks(character); }
      }
      character.data.speech = result.answer.slice(0, 240);
      character.data.spoken_at = Date.now() / 1000;
      office.speech.spokenEvents.push({ speaker_kind: 'agent', speaker_id: character.id, speaker_name: character.data.name,
        text: character.data.speech, created_at: character.data.spoken_at, duration: 20 });
      office.speech.renderTalk(office.staff.characters.map((entry) => entry.data), office.speech.latestDialogues);
    } catch (error) {
      if (office.ui.activeCharacter === character) {
        await loadChat(character);
        if (office.ui.activeCharacter !== character) return;
        office.ui.dialogStatus.textContent = `Chưa có phản hồi: ${error.message}. Có thể thử lại cùng tin nhắn; hệ thống không tạo trùng việc.`;
        const retry = document.createElement('button'); retry.type = 'button'; retry.textContent = 'Thử lại';
        retry.addEventListener('click', () => { retry.remove(); sendChat(character, message, requestId); });
        office.ui.dialogStatus.append(retry);
      }
    } finally {
      typing.remove(); character.pendingReply = false;
      if (office.ui.activeCharacter === character) office.ui.chatLog.querySelectorAll('.typing').forEach(line => line.remove());
      office.speech.syncBubbles();
      button.disabled = Boolean(office.ui.activeCharacter?.pendingReply);
    }
  }
  office.ui.chatForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const character = office.ui.activeCharacter;
    if (!character || character.pendingReply || office.ui.chatForm.querySelector('button').disabled) return;
    const message = office.ui.chatForm.elements.message.value.trim();
    if (!message) return;
    chatLine('Bạn', message, true);
    office.ui.chatForm.elements.message.value = '';
    office.ui.chatDrafts.delete(character.id);
    // Secure-context UUID API may be unavailable on an HTTP LAN deployment.
    const requestId = globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`;
    await sendChat(character, message, requestId);
  });
  office.ui.taskForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const character = office.ui.activeCharacter;
    if (!character) return;
    const button = office.ui.taskForm.querySelector('button'); button.disabled = true;
    try {
      await sendAgentForm(office.mount, office.ui.taskForm, `/companies/${mount.dataset.company}/agents/${character.id}/tasks`);
      office.ui.dialogStatus.textContent = 'Đã giao việc. Liêm\'s sẽ gửi bản nháp vào Mailbox để bạn duyệt.';
      office.ui.taskForm.reset();
      await office.live.refreshAgents();
      await office.tasks.loadAgentTasks(character);
    } catch (error) { office.ui.dialogStatus.textContent = `Chưa giao được việc: ${error.message}`; }
    finally { button.disabled = false; }
  });
  return { openDialog };
}
