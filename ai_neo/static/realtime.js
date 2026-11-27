// One company stream per page. Events contain revisions only, never credentials.
(() => {
  const header = document.querySelector('[data-company-health]');
  if (!header) return;
  const base = header.dataset.companyHealth;
  const indicator = header.querySelector('[data-live-state]');
  const originalForms = new WeakMap();
  const formState = form => JSON.stringify([...form.elements]
    .filter(input => input.name && input.name !== 'csrf')
    .map(input => [input.name, input.value, input.checked]));
  const region = () => document.querySelector('[data-live-region]');
  const rememberForms = () => region()?.querySelectorAll('form').forEach(form => originalForms.set(form, formState(form)));
  const dirty = () => [...(region()?.querySelectorAll('form') || [])]
    .some(form => originalForms.get(form) !== formState(form)) ||
    (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName) && !!document.activeElement.closest('[data-live-region]'));
  let revision = null, stream = null, fetching = false, needed = false, timer = null;
  let stopped = false;
  const notice = document.createElement('p');
  notice.className = 'muted'; notice.setAttribute('role', 'status'); notice.hidden = true;
  if (region()) region().before(notice);
  rememberForms();

  function queueRefresh() {
    if (!region() || stopped) return;
    needed = true;
    clearTimeout(timer);
    timer = setTimeout(refresh, 250);
  }
  async function refresh() {
    if (!needed || fetching || !region() || stopped) return;
    if (dirty()) {
      notice.hidden = false;
      notice.textContent = 'Có trạng thái mới. Phần bạn đang nhập được giữ nguyên; gửi/lưu biểu mẫu hoặc hoàn tác phần nhập để cập nhật.';
      return;
    }
    fetching = true; needed = false;
    let retryDelay = 250;
    try {
      const url = new URL(location.href);
      url.searchParams.delete('tools'); // Refreshing the UI must not probe an external MCP service.
      const response = await fetch(url, { credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(15000) });
      if (!response.ok) throw new Error('refresh');
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const updated = page.querySelector('[data-live-region]');
      if (!updated) {
        stopped = true; stream?.close();
        indicator.textContent = 'Cần đăng nhập lại để cập nhật';
        return;
      }
      if (dirty()) { needed = true; return; }
      const expanded = [...region().querySelectorAll('details')].map(node => node.open);
      const scroll = { x: scrollX, y: scrollY };
      updated.querySelectorAll('script').forEach(node => node.remove());
      region().replaceWith(updated);
      updated.querySelectorAll('details').forEach((node, index) => { if (expanded[index]) node.open = true; });
      document.dispatchEvent(new Event('workspace:render'));
      rememberForms();
      scrollTo(scroll.x, scroll.y);
      notice.hidden = true;
    } catch {
      needed = true; retryDelay = 5000;
      notice.hidden = false;
      notice.textContent = 'Chưa lấy được trạng thái mới; đang tự kết nối lại.';
    } finally {
      fetching = false;
      if (needed && !stopped) timer = setTimeout(refresh, retryDelay);
    }
  }
  function connect() {
    if (stopped || document.hidden || stream || !window.EventSource) return;
    stream = new EventSource(`${base}/events`);
    stream.onopen = () => { indicator.textContent = '● Cập nhật trực tiếp'; };
    stream.onerror = () => { indicator.textContent = 'Đang kết nối lại · tự cập nhật dự phòng'; };
    stream.addEventListener('signed-out', () => {
      stopped = true; stream.close(); stream = null;
      indicator.textContent = 'Phiên đăng nhập đã kết thúc';
    });
    stream.addEventListener('change', event => {
      const data = JSON.parse(event.data);
      if (data.revision === revision) return;
      revision = data.revision;
      document.dispatchEvent(new CustomEvent('workspace:change', { detail: data }));
      queueRefresh();
    });
  }
  document.addEventListener('input', () => { if (needed && !dirty()) queueRefresh(); });
  document.addEventListener('change', () => { if (needed && !dirty()) queueRefresh(); });
  document.addEventListener('reset', () => { setTimeout(() => { if (needed) queueRefresh(); }, 0); });
  document.addEventListener('focusout', () => { setTimeout(() => { if (needed && !dirty()) queueRefresh(); }, 0); });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { stream?.close(); stream = null; }
    else { connect(); queueRefresh(); }
  });
  window.addEventListener('pagehide', () => { stream?.close(); stream = null; });
  window.addEventListener('pageshow', connect);
  // Fallback for a proxy that refuses streaming. No provider/model calls.
  setInterval(() => {
    if (!document.hidden && (!stream || stream.readyState !== EventSource.OPEN)) queueRefresh();
  }, 15000);
  if (!window.EventSource) indicator.textContent = 'Tự cập nhật định kỳ';
  connect();
})();
