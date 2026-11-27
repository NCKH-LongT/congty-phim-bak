/* Status polling reads local observations only. A user click probes MCP. */
(() => {
  const header = document.querySelector('[data-company-health]');
  if (!header) return;
  const base = header.dataset.companyHealth;
  const state = header.querySelector('[data-film-state]');
  const label = header.querySelector('[data-film-label]');
  const message = header.querySelector('[data-film-message]');
  const checked = header.querySelector('[data-film-checked]');
  const issues = header.querySelector('[data-film-issues]');
  const form = header.querySelector('[data-film-check]');
  const button = form.querySelector('button');
  let pending = false;
  let probing = false;
  let retryAt = 0;
  let configured = false;
  const updateButton = () => {
    const seconds = Math.max(0, Math.ceil((retryAt - Date.now()) / 1000));
    button.disabled = probing || !configured || seconds > 0;
    button.textContent = probing ? 'Đang kiểm tra…' : seconds ? `Thử lại sau ${seconds}s` : '↻ Kiểm tra';
  };
  function render(data) {
    state.dataset.filmState = data.state;
    label.textContent = data.label;
    message.textContent = data.message;
    checked.textContent = data.checked_at ? `Ghi nhận: ${new Date(data.checked_at * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' })} (UTC+7)` : '';
    issues.hidden = !data.issue_count;
    issues.textContent = `⚠ ${data.issue_count} tác vụ đồng bộ đang chờ / cần xử lý · xem nhật ký`;
    configured = data.configured;
    header.querySelector('[data-film-reconnect]').hidden = !['auth_error', 'disconnected'].includes(data.state);
    retryAt = Date.now() + data.retry_after * 1000;
    updateButton();
  }
  async function load(probe = false) {
    if (pending) return;
    pending = true;
    probing = probe;
    updateButton();
    try {
      const response = await fetch(`${base}/film/${probe ? 'check' : 'health.json'}`, {
        method: probe ? 'POST' : 'GET',
        ...(probe ? { body: new URLSearchParams(new FormData(form)) } : {}),
        credentials: 'same-origin', cache: 'no-store',
        signal: AbortSignal.timeout(probe ? 150000 : 15000),
      });
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('status');
      render(await response.json());
    } catch {
      state.dataset.filmState = 'stale';
      label.textContent = 'Chưa đọc được trạng thái';
      message.textContent = 'Kiểm tra mạng hoặc tải lại trang để đăng nhập lại; chưa thể kết luận Film Studio mất kết nối.';
    } finally {
      pending = false;
      probing = false;
      updateButton();
    }
  }
  form.addEventListener('submit', event => { event.preventDefault(); if (!button.disabled) load(true); });
  load();
  document.addEventListener('workspace:change', () => load());
  setInterval(() => { if (!document.hidden) load(); }, 30000);
  setInterval(updateButton, 1000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
