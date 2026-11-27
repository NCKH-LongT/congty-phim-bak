import { followChat } from './office/chat-requests.js';

const panel = document.querySelector('.iso-chat');
if (panel) {
  const base = `/companies/${encodeURIComponent(panel.dataset.company)}/agents/${encodeURIComponent(panel.dataset.agent)}`;
  const form = document.getElementById('iso-chat-form');
  const message = document.getElementById('iso-chat-message');
  const log = document.getElementById('iso-chat-log');
  const status = document.getElementById('iso-chat-status');
  const send = form.querySelector('button[type="submit"]');
  const suggestions = panel.querySelector('.iso-suggestions');
  const initialSuggestions = [...suggestions.querySelectorAll('button')].map(button => ({
    label: button.textContent, value: button.dataset.isoSuggestion,
  }));
  let monitoring = '';

  function showSuggestions(options) {
    suggestions.replaceChildren();
    const choices = options.length ? options.map(option => ({ label: option, value: option })) : initialSuggestions;
    for (const option of choices) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'secondary-button';
      button.textContent = option.label;
      button.addEventListener('click', () => {
        message.value = option.value;
        message.focus();
      });
      suggestions.append(button);
    }
  }

  function line(author, content, own = false) {
    const item = document.createElement('div');
    item.className = `iso-chat-line${own ? ' own' : ''}`;
    const name = document.createElement('strong');
    name.textContent = author;
    const body = document.createElement('p');
    body.textContent = content;
    item.append(name, body);
    log.append(item);
  }

  async function loadHistory() {
    const response = await fetch(`${base}/chat.json`, {
      credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(15000),
    });
    if (!response.ok) throw new Error(`Không tải được hội thoại (HTTP ${response.status}).`);
    const data = await response.json();
    log.replaceChildren();
    for (const turn of data.history || []) {
      line('Bạn', turn.question, true);
      line('Liêm ISO', turn.answer);
    }
    for (const pending of data.pending || []) {
      line('Bạn · đang chờ', pending.question, true);
      if (pending.error) line('Hệ thống', pending.error);
    }
    const latest = (data.history || []).at(-1);
    showSuggestions(Array.isArray(latest?.suggestions) ? latest.suggestions : []);
    if (!log.childElementCount) line('Liêm ISO', 'Xin chào. Hãy chọn một gợi ý hoặc nhập yêu cầu quy trình của bạn.');
    log.scrollTop = log.scrollHeight;
    const active = (data.pending || []).find(item => ['queued', 'pending'].includes(item.status));
    if (active && monitoring !== active.request_id) {
      monitoring = active.request_id;
      send.disabled = true;
      followChat(base, active.request_id, {
        resume: true, onProgress: (_state, text) => { status.textContent = text; },
      }).then(refreshAfterChat).catch(error => { status.textContent = error.message; })
        .finally(() => { monitoring = ''; send.disabled = false; });
    }
  }

  async function refreshReleases() {
    const response = await fetch(location.pathname, { cache: 'no-store' });
    if (!response.ok) return;
    const page = new DOMParser().parseFromString(await response.text(), 'text/html');
    const updated = page.querySelector('#iso-releases');
    if (updated) document.querySelector('#iso-releases')?.replaceWith(updated);
    const updatedBuilds = page.querySelector('#iso-company-builds');
    if (updatedBuilds) document.querySelector('#iso-company-builds')?.replaceWith(updatedBuilds);
  }
  async function refreshAfterChat() {
    await loadHistory();
    await refreshReleases();
  }
  window.addEventListener('pageshow', event => {
    if (event.persisted) refreshReleases().catch(() => {});
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') refreshReleases().catch(() => {});
  });
  showSuggestions([]);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const question = message.value.trim();
    if (!question || send.disabled) return;
    send.disabled = true;
    status.textContent = 'Đang lưu tin nhắn…';
    try {
      await followChat(base, crypto.randomUUID(), {
        message: question, csrf: form.elements.csrf.value,
        onProgress: (_state, text) => { status.textContent = text; },
      });
      message.value = '';
      status.textContent = 'Liêm ISO đã trả lời.';
      await refreshAfterChat();
    } catch (error) {
      status.textContent = error.message;
      await loadHistory().catch(() => {});
    } finally {
      send.disabled = false;
    }
  });
  loadHistory().catch(error => { status.textContent = error.message; });
}
