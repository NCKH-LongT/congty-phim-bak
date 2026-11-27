(() => {
  const root = document.querySelector('[data-direct-film-url]');
  if (!root) return;
  const base = root.dataset.directFilmUrl;
  let stream, refreshing = false, pending = false, lastRevision = null;
  const region = () => document.querySelector('[data-live-region]');
  const indicator = message => {
    const label = document.querySelector('[data-direct-live]');
    if (label) label.textContent = message;
  };
  const dirty = () => !!document.activeElement?.closest('[data-live-region] form') ||
    [...(region()?.querySelectorAll('input, textarea, select') || [])]
      .some(field => field.dataset.initial !== undefined && field.value !== field.dataset.initial);
  const remember = () => region()?.querySelectorAll('input, textarea, select').forEach(field => {
    field.dataset.initial = field.value;
  });
  function attachUploads() {
    document.querySelectorAll('[data-direct-upload]').forEach(form => {
      if (form.dataset.bound) return;
      form.dataset.bound = '1';
      form.addEventListener('submit', async event => {
        event.preventDefault();
        const file = form.elements.asset.files[0];
        const output = form.querySelector('output');
        if (!file) return;
        output.textContent = 'Đang tải file lên…';
        try {
          const response = await fetch(`${form.dataset.endpoint}/${form.elements.step_key.value}`, {
            method: 'POST', body: file, credentials: 'same-origin',
            headers: {'Content-Type': file.type, 'X-CSRF-Token': form.dataset.csrf}
          });
          const result = await response.json();
          if (!response.ok) throw new Error(result.error || 'Tải file thất bại.');
          window.location.reload();
        } catch (error) { output.textContent = error.message; }
      });
    });
  }
  async function refresh() {
    if (!pending || refreshing || dirty()) return;
    refreshing = true;
    try {
      const response = await fetch(base, {credentials: 'same-origin', cache: 'no-store',
        signal: AbortSignal.timeout(15000)});
      if (!response.ok) throw new Error('refresh');
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      const oldRegion = region(), updated = page.querySelector('[data-live-region]');
      if (!oldRegion || !updated || dirty()) return;
      const opened = [...oldRegion.querySelectorAll('details')].map(node => node.open);
      updated.querySelectorAll('script').forEach(node => node.remove());
      oldRegion.replaceWith(updated);
      updated.querySelectorAll('details').forEach((node, i) => { node.open = opened[i] || false; });
      pending = false; remember(); attachUploads();
      indicator('● Đã cập nhật trực tiếp');
    } catch { indicator('Mất kết nối tạm thời; đang thử lại'); }
    finally { refreshing = false; }
  }
  function connect() {
    if (stream || document.hidden || !window.EventSource) return;
    stream = new EventSource(`${base}/events`);
    stream.onopen = () => indicator('● Đang cập nhật trực tiếp');
    stream.onerror = () => indicator('Đang kết nối lại · tự kiểm tra dự phòng');
    stream.addEventListener('change', event => {
      const {revision} = JSON.parse(event.data);
      if (revision !== lastRevision) { lastRevision = revision; pending = true; refresh(); }
    });
  }
  document.addEventListener('input', () => { if (pending) setTimeout(refresh, 300); });
  document.addEventListener('focusout', () => { if (pending) setTimeout(refresh, 300); });
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) { stream?.close(); stream = null; }
    else { connect(); pending = true; refresh(); }
  });
  window.addEventListener('pagehide', () => { stream?.close(); stream = null; });
  setInterval(() => { if (!document.hidden && (!stream || stream.readyState !== EventSource.OPEN)) {
    pending = true; refresh();
  } }, 15000);
  remember(); attachUploads(); connect();
})();
