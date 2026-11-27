import { mailElement } from './dom.js';
// Employee tasks, review actions and result details.

export function createTaskPanel(office) {
  const { mount } = office;
  let selectedProject = '', selectedAgent = '';
  async function loadAgentTasks(character) {
    if (office.ui.taskLoads.has(character.id)) return office.ui.taskLoads.get(character.id);
    const pending = (async () => {
      try {
        const response = await fetch(`/companies/${mount.dataset.company}/agents/${character.id}/tasks.json`,
          { credentials: 'same-origin' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const result = await response.json();
        if (office.ui.activeCharacter !== character || !office.ui.dialog.open) return;
        const snapshot = JSON.stringify(result);
        if (snapshot === office.ui.workSnapshot) return;
        office.ui.workSnapshot = snapshot;
        const list = document.getElementById('agent-work-list');
        const expanded = new Set([...list.querySelectorAll('details[open]')].map((item) => item.dataset.taskId));
        list.replaceChildren();
        if (!result.tasks.length) list.append(mailElement('p', 'muted', 'Chưa có việc được giao tại đây.'));
        if (selectedAgent !== character.id) { selectedProject = ''; selectedAgent = character.id; }
        const projectKey = task => task.project_id || '__unassigned__';
        const projects = new Map();
        result.tasks.forEach(task => {
          const key = projectKey(task);
          if (!projects.has(key)) projects.set(key, { name: task.project_name || 'Việc không thuộc dự án', tasks: [] });
          projects.get(key).tasks.push(task);
        });
        const focused = result.tasks.find(task => task.id === office.ui.focusedWorkId);
        if (focused) selectedProject = projectKey(focused);
        if (!projects.has(selectedProject)) selectedProject = projects.keys().next().value || '';
        const tabs = mailElement('div', 'project-tabs'); tabs.setAttribute('role', 'tablist'); tabs.setAttribute('aria-label', 'Dự án của nhân viên');
        const panels = new Map(), buttons = new Map();
        function activateProject(key) {
          selectedProject = key;
          for (const [id, panel] of panels) panel.hidden = id !== key;
          for (const [id, button] of buttons) button.setAttribute('aria-selected', String(id === key));
        }
        for (const [key, project] of projects) {
          const pending = project.tasks.filter(task => task.status === 'review' || task.status === 'waiting_input').length;
          const button = mailElement('button', 'project-tab', `${project.name}${pending ? ` · ${pending} chờ duyệt` : ''}`);
          button.type = 'button'; button.dataset.projectKey = key; button.setAttribute('role', 'tab'); button.addEventListener('click', () => activateProject(key));
          const panel = mailElement('div', 'project-task-panel'); panel.setAttribute('role', 'tabpanel');
          buttons.set(key, button); panels.set(key, panel); tabs.append(button);
        }
        if (projects.size) { list.append(tabs, ...panels.values()); activateProject(selectedProject); }
        result.tasks.forEach((task, index) => {
          const projectPanel = panels.get(projectKey(task));
          const card = mailElement('details', `agent-work-item work-${task.status}`);
          card.dataset.taskId = task.id;
          card.open = expanded.has(task.id) || task.id === office.ui.focusedWorkId || index === 0 && task.status !== 'done';
          const summary = mailElement('summary');
          summary.append(mailElement('strong', '', office.ui.workLabels[task.status] || task.status),
            mailElement('span', '', task.title));
          card.append(summary);
          if (task.kind === 'workflow') {
            if (task.error) card.append(mailElement('p', 'agent-work-error', task.error));
            card.append(mailElement('p', 'muted', `Workflow · Phiên bản ${task.input_revision}`));
            const link = mailElement('a', 'mail-task-link', 'Xem kết quả / duyệt tại đây →');
            link.href = `/companies/${mount.dataset.company}/workflow/jobs/${task.id}`;
            link.addEventListener('click', event => {
              if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
              event.preventDefault(); office.results.open(task.id,'workflow',character.data.department_id);
            });
            card.append(link); projectPanel.append(card); return;
          }
          if (task.result) card.append(mailElement('pre', 'task-result', task.result));
          if (task.error) card.append(mailElement('p', 'agent-work-error', task.error));
          if (task.status === 'queued') card.append(mailElement('p', 'muted', task.waiting_for ? `Chờ bạn duyệt việc trước: ${task.waiting_for}` : 'Worker sẽ nhận việc khi đến lượt. Trạng thái tự cập nhật tại đây.'));
          if (task.status === 'running') card.append(mailElement('p', 'muted', 'Model phòng ban đang tạo kết quả. Bạn có thể đóng popup và quay lại sau.'));
          if (['queued', 'review', 'error', 'cancelled'].includes(task.status)) {
            const form = mailElement('form', 'agent-work-action');
            const button = mailElement('button', 'secondary-button', task.status === 'cancelled' ? 'Làm lại công việc' : 'Hủy công việc');
            button.type = 'submit'; form.append(button);
            const feedback = mailElement('p', 'agent-work-feedback'); feedback.setAttribute('role', 'status');
            form.addEventListener('submit', async event => {
              event.preventDefault(); button.disabled = true;
              try {
                const action = task.status === 'cancelled' ? 'retry' : 'cancel';
                const response = await fetch(`/companies/${mount.dataset.company}/tasks/${task.id}/${action}`, {
                  method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/x-www-form-urlencoded', Accept: 'application/json' },
                  body: new URLSearchParams({ csrf: mount.dataset.csrf }),
                });
                if (!response.ok) throw new Error('Công việc đã thay đổi hoặc đang chạy. Hãy tải lại.');
                office.ui.workSnapshot = ''; await loadAgentTasks(character); await office.live.refreshAgents();
              } catch (error) { feedback.textContent = error.message; }
              finally { button.disabled = false; }
            });
            card.append(form, feedback);
          }
          if (['review', 'error', 'manual'].includes(task.status)) {
            const form = mailElement('form', 'agent-work-action');
            if (task.status !== 'error') {
              const label = mailElement('label', '', 'Mức hài lòng');
              const rating = mailElement('select'); rating.name = 'rating';
              for (let value = 1; value <= 5; value++) rating.add(new Option(`${value} sao`, String(value), value === 4, value === 4));
              label.append(rating); form.append(label);
              card.append(mailElement('p', 'muted', 'Chỉ trả lương sau khi bạn duyệt kết quả.'));
            }
            const button = mailElement('button', '', task.status === 'error' ? 'Thử lại công việc' : 'Duyệt & trả lương');
            button.type = 'submit'; button.value = task.status === 'error' ? 'retry' : 'complete'; form.append(button);
            if (task.status === 'review') {
              const label = mailElement('label', '', 'Góp ý / lý do');
              const input = mailElement('textarea'); input.name = 'feedback'; input.maxLength = 2000; label.append(input); form.append(label);
              for (const [action, text] of [['revise', 'Yêu cầu sửa'], ['reject', 'Từ chối và dừng']]) {
                const control = mailElement('button', 'secondary-button', text); control.type = 'submit'; control.value = action; form.append(control);
              }
            }
            const feedback = mailElement('p', 'agent-work-feedback'); feedback.setAttribute('role', 'status');
            form.addEventListener('submit', async (event) => {
              event.preventDefault(); button.disabled = true;
              try {
                const body = new URLSearchParams(new FormData(form)); body.set('csrf', mount.dataset.csrf);
                const action = event.submitter?.value || (task.status === 'error' ? 'retry' : 'complete');
                const response = await fetch(`/companies/${mount.dataset.company}/tasks/${task.id}/${action}`, {
                  method: 'POST', credentials: 'same-origin',
                  headers: { 'Content-Type': 'application/x-www-form-urlencoded', Accept: 'application/json' }, body,
                });
                if (!response.ok) throw new Error('Trạng thái đã thay đổi hoặc chưa thể thực hiện. Hãy tải lại công việc.');
                await loadAgentTasks(character);
                await office.live.refreshAgents();
                await office.mail.refreshMailbox();
              } catch (error) { feedback.textContent = error.message; }
              finally { button.disabled = false; }
            });
            card.append(form, feedback);
          }
          projectPanel.append(card);
        });
        if (office.ui.focusedWorkId) {
          const target = [...list.querySelectorAll('[data-task-id]')].find((card) => card.dataset.taskId === office.ui.focusedWorkId);
          if (target) { target.scrollIntoView({ block: 'nearest' }); office.ui.focusedWorkId = null; }
        }
      } catch (error) {
        if (office.ui.activeCharacter === character) document.getElementById('agent-work-activity').textContent = `Chưa tải được công việc: ${error.message}`;
      }
    })();
    office.ui.taskLoads.set(character.id, pending);
    try { await pending; } finally { office.ui.taskLoads.delete(character.id); }
  }
  return { loadAgentTasks };
}
