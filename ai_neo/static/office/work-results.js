import { mailElement } from './dom.js';

// Render the existing review forms in a modal, using the same protected routes.
export function createWorkResults(office) {
  const { mount } = office;
  const base = `/companies/${mount.dataset.company}`;
  const dialog = mount.querySelector('#office-results-dialog');
  const department = dialog.querySelector('[data-results-department]');
  const jobs = dialog.querySelector('[data-results-jobs]');
  const projects = dialog.querySelector('[data-results-projects]');
  const content = dialog.querySelector('[data-results-content]');
  const status = dialog.querySelector('[data-results-status]');
  let rows = [], selected = null, selectedProject = '', epoch = 0, saving = false, pending = false, opener = null;
  const originals = new WeakMap();
  const formState = form => JSON.stringify([...new FormData(form)]);
  const dirty = () => [...content.querySelectorAll('form')].some(form => originals.get(form) !== formState(form));
  const pathFor = row => `${base}/${row.kind === 'workflow' ? 'workflow/jobs' : 'tasks'}/${row.id}`;
  const keyFor = row => `${row.kind}:${row.id}`;
  const projectFor = row => row.project_id || '__unassigned__';
  function message(text) { status.textContent = text; }

  function renderProjects() {
    const groups = new Map();
    for (const row of rows.filter(row => !department.value || row.department_id === department.value)) {
      const key = projectFor(row);
      if (!groups.has(key)) groups.set(key, { name: row.project_name || 'Việc không thuộc dự án', pending: 0 });
      if (['review', 'waiting_input'].includes(row.status)) groups.get(key).pending++;
    }
    if (!groups.has(selectedProject)) selectedProject = groups.keys().next().value || '';
    projects.replaceChildren();
    for (const [key, group] of groups) {
      const tab = mailElement('button', 'project-tab', `${group.name}${group.pending ? ` · ${group.pending} chờ duyệt` : ''}`);
      tab.type = 'button'; tab.dataset.projectKey = key; tab.setAttribute('role', 'tab'); tab.setAttribute('aria-selected', String(key === selectedProject));
      tab.addEventListener('click', () => {
        if (saving || key === selectedProject) return;
        if (dirty() && !window.confirm('Bỏ phần góp ý chưa gửi để xem dự án khác?')) return;
        selectedProject = key; selected = null; content.replaceChildren(); ++epoch;
        renderProjects(); renderChoices(); changeSelection();
      });
      projects.append(tab);
    }
  }
  function renderChoices() {
    jobs.replaceChildren();
    for (const row of rows.filter(row => projectFor(row) === selectedProject && (!department.value || row.department_id === department.value))) {
      jobs.add(new Option(`${office.ui.workLabels[row.status] || row.status} · ${row.agent_name} · ${row.title}`, keyFor(row)));
    }
    if (selected && [...jobs.options].some(option => option.value === keyFor(selected))) jobs.value = keyFor(selected);
  }
  async function list() {
    const response = await fetch(`${base}/office-results.json`, { credentials: 'same-origin', cache: 'no-store' });
    if (!response.ok) throw new Error('Chưa tải được danh sách công việc.');
    const data = await response.json();
    rows = data.jobs;
    renderProjects();
    renderChoices();
  }
  async function load(force = false) {
    if (!selected || !dialog.open || saving) return;
    if (!force && dirty()) { pending = true; message('Có cập nhật mới. Góp ý đang nhập được giữ nguyên.'); return; }
    const ticket = ++epoch, row = selected;
    try {
      const response = await fetch(`${pathFor(row)}?office_popup=1`, { credentials: 'same-origin', cache: 'no-store' });
      const html = new DOMParser().parseFromString(await response.text(), 'text/html');
      const detail = html.querySelector('[data-office-job-detail]');
      if (!response.ok || !detail || detail.dataset.officeJobDetail !== row.id) throw new Error('Không tải được kết quả. Kiểm tra phiên đăng nhập và quyền công ty.');
      if (ticket !== epoch || !dialog.open) return;
      if (!force && dirty()) { pending = true; return; }
      detail.querySelectorAll('script').forEach(node => node.remove());
      detail.querySelectorAll('a').forEach(link => { link.target = '_blank'; link.rel = 'noopener noreferrer'; });
      content.replaceChildren(detail);
      document.dispatchEvent(new Event('workspace:render'));
      content.querySelectorAll('form').forEach(form => originals.set(form, formState(form)));
      pending = false; message('Trạng thái tự cập nhật. Duyệt tại đây sẽ giữ bạn trong văn phòng.');
    } catch (error) { if (ticket === epoch) message(error.message); }
  }
  function changeSelection() {
    if (saving) return;
    if (dirty() && !window.confirm('Bỏ phần góp ý chưa gửi để xem công việc khác?')) {
      department.value = selected?.department_id || ''; selectedProject = selected ? projectFor(selected) : selectedProject;
      renderProjects(); renderChoices(); return;
    }
    selected = rows.find(row => keyFor(row) === jobs.value) || null;
    content.replaceChildren(); ++epoch;
    if (selected) load(true); else message('Phòng ban này chưa có công việc.');
  }
  async function open(id = '', kind = 'workflow', departmentId = '') {
    if (saving) return;
    if (dialog.open && dirty() && !window.confirm('Bỏ phần góp ý chưa gửi để xem công việc khác?')) return;
    opener = document.activeElement;
    if (!dialog.open) dialog.showModal();
    message('Đang tải công việc…');
    department.replaceChildren(new Option('Tất cả phòng ban', ''));
    office.data.departments.forEach(item => department.add(new Option(item.name,item.id)));
    department.value = departmentId;
    selected = id ? { id,kind } : null;
    content.replaceChildren(); ++epoch;
    try {
      await list();
      if (!dialog.open) return;
      selected = rows.find(row => row.id === id && row.kind === kind) || selected || rows.find(row => keyFor(row) === jobs.value);
      if (selected) {
        if (selected.department_id) department.value = selected.department_id;
        selectedProject = projectFor(selected); renderProjects(); renderChoices(); await load(true);
      } else message('Chưa có công việc trong phòng ban đã chọn.');
    } catch (error) { message(error.message); }
  }
  dialog.querySelector('[data-results-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => { ++epoch; content.replaceChildren(); selected = null; opener?.focus(); });
  department.addEventListener('change', () => { renderProjects(); renderChoices(); changeSelection(); });
  jobs.addEventListener('change', changeSelection);
  dialog.querySelector('[data-results-refresh]').addEventListener('click', () => load());
  content.addEventListener('input', () => { if (pending && !dirty()) load(); });
  content.addEventListener('click', event => {
    if (event.target.closest('[data-reel-open]')) content.querySelector('#film-reel')?.showModal();
    if (event.target.closest('[data-reel-close]')) content.querySelector('#film-reel')?.close();
  });
  content.addEventListener('submit', async event => {
    const form = event.target;
    if (form.method === 'dialog') return;
    event.preventDefault();
    if (saving || !selected) return;
    const submitted = selected;
    const target = new URL(event.submitter?.getAttribute('formaction') || form.action, location.href);
    if (target.origin !== location.origin || !target.pathname.startsWith(pathFor(selected) + '/')) {
      message('Thao tác kết nối/xác nhận riêng: mở liên kết cấu hình trong tab mới.'); return;
    }
    const body = new URLSearchParams(new FormData(form));
    if (event.submitter?.name) body.set(event.submitter.name,event.submitter.value);
    body.set('csrf',mount.dataset.csrf);
    const controls = [...dialog.querySelectorAll('button,select,input,textarea')].map(control => [control,control.disabled]);
    controls.forEach(([control]) => { control.disabled = true; });
    saving = true; message('Đang gửi quyết định…');
    try {
      const response = await fetch(target, { method:'POST',credentials:'same-origin',
        headers:{ 'Content-Type':'application/x-www-form-urlencoded', Accept:'application/json' },body });
      const text = await response.text();
      if (!dialog.open || selected !== submitted) return;
      if (!response.ok) {
        let detail;
        try { detail = JSON.parse(text).error; } catch { detail = new DOMParser().parseFromString(text,'text/html').querySelector('.error,main p')?.textContent; }
        throw new Error(detail || `Chưa xử lý được yêu cầu (HTTP ${response.status}).`);
      }
      if (response.redirected && new URL(response.url).pathname !== pathFor(submitted)) {
        const expired = new URL(response.url).pathname === '/login';
        message(expired ? 'Phiên đăng nhập đã hết hạn. Đăng nhập lại trước khi gửi quyết định: ' : 'Mở trang xác nhận để hoàn tất: ');
        const link = mailElement('a','mail-task-link', expired ? 'Đăng nhập' : 'Mở xác nhận');
        link.href = response.url; link.target = '_blank'; link.rel = 'noopener noreferrer'; status.append(link);
        return;
      }
      saving = false;
      await load(true); await list();
      await Promise.allSettled([office.live.refreshAgents(),office.mail.refreshMailbox()]);
      if (office.ui.activeCharacter) office.tasks.loadAgentTasks(office.ui.activeCharacter);
    } catch (error) { if (dialog.open && selected === submitted) message(error.message); }
    finally { saving = false; controls.forEach(([control,disabled]) => { control.disabled = disabled; }); }
  });
  function refresh() {
    if (!dialog.open || saving) return;
    load();
    list().catch(() => {}); // Keep the current result if the list request is temporarily unavailable.
  }
  document.addEventListener('workspace:change', refresh);
  setInterval(() => { if (!document.hidden) refresh(); },15000);
  mount.querySelectorAll('[data-open-work-results]').forEach(button => button.addEventListener('click', () =>
    open('', 'workflow', button.dataset.openWorkResults === 'agent' ? office.ui.activeCharacter?.data.department_id || '' : '')));
  return { open, isOpen: () => dialog.open };
}
