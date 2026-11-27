import { mailElement } from './dom.js';
// Mailbox threads, replies, charts and links to work results.
import { installSociety, financeCard } from '../society.js';

export function createMailbox(office) {
  const { mount } = office;
  const mailList = document.getElementById('office-mail-list');
  const mailDetail = document.getElementById('office-mail-detail');
  const mailSearch = document.getElementById('office-mail-search');
  let mailboxMails = [], selectedMailId = null, mailFilter = 'all';
  let refreshPromise = null, mailboxSnapshot = '';
  const mailIcons = { director: '📊', draft: '📝', task_error: '⚠️', work: '✅', idle: '🙋', loan: '🏦',
    promotion: '🏅', owner_reply: '↩', food: '🍜', play: '🎮', clarification: '💬', request_recovery: '🛠' };
  const mailTime = (value) => new Date(value.replace(' ', 'T') + 'Z').toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' }) + ' (giờ Việt Nam)';

  function mailUnread(mail) { return !mail.is_read || mail.replies.some((reply) => reply.kind !== 'owner_reply' && !reply.is_read); }
  function mailWorkLink(mail, agentId) {
    const completed = mail.kind === 'work' || mail.task_status === 'done';
    const historical = mail.job_id && mail.workflow_decision && !['pending', 'needs_input'].includes(mail.workflow_decision);
    const label = mail.kind === 'request_recovery' ? 'Xem tiến độ xử lý và công việc →' : historical ? 'Xem kết quả và trạng thái hiện tại →' : mail.kind === 'clarification' ? 'Chọn phương án và bổ sung thông tin →'
      : completed ? 'Xem nội dung công việc đã hoàn thành →' : 'Xem toàn bộ và duyệt công việc →';
    const link = mailElement('a', 'mail-task-link', label);
    if (mail.job_id) {
      const anchor = mail.kind === 'clarification' ? '#answer-input' : mail.run_id ? `#run-${mail.run_id}` : '';
      link.href = `/companies/${mount.dataset.company}/workflow/jobs/${mail.job_id}${anchor}`;
      link.addEventListener('click', event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault(); office.results.open(mail.job_id);
      });
      return link;
    }
    link.href = `/companies/${mount.dataset.company}/tasks/${mail.task_id}`;
    link.addEventListener('click', (event) => {
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      const character = office.staff.characterById.get(agentId);
      if (character) { event.preventDefault(); office.chat.openDialog(character, mail.task_id); }
    });
    return link;
  }
  function updateMailCount() {
    const unread = mailboxMails.filter(mailUnread).length;
    document.getElementById('office-mail-count').textContent = unread ? `(${unread})` : '';
    document.dispatchEvent(new Event('mailbox-changed'));
  }
  function renderMailReport(report) {
    if (report.type === 'economy') return financeCard(report.cash);
    const card = mailElement('div', 'mail-report');
    const metrics = mailElement('div', 'mail-report-metrics');
    if (report.type === 'department_skill') {
      card.append(mailElement('h4', '', `📚 ${report.label}`));
      card.append(mailElement('p', '', `🏢 ${report.department} · Bản gốc v${report.base_version}`));
      card.append(mailElement('p', '', `🤖 ${report.model || 'Phó giám đốc cải tiến'}`));
      const skills = mailElement('a', 'mail-task-link', 'Xem, sửa hoặc duyệt skill →');
      skills.href = `/companies/${mount.dataset.company}/skills#${encodeURIComponent(report.department_id)}`;
      card.append(skills);
      return card;
    }
    if (report.type === 'film_sync') {
      card.append(mailElement('h4', '', `🎬 ${report.label}`));
      const plan = mailElement('a', 'mail-task-link', 'Mở kế hoạch và tiến độ Film Studio →');
      plan.href = `/companies/${mount.dataset.company}/studio#plan-${encodeURIComponent(report.plan_id)}`;
      card.append(plan);
      return card;
    }
    if (report.type === 'image_model_recovery') {
      card.append(mailElement('h4', '', `🛠 ${report.label}`));
      card.append(mailElement('p', '', `🤖 ${report.source_model} → ${report.model}`));
      card.append(mailElement('p', '', `💰 Dự trù $${Number(report.image_unit_cost).toFixed(4)}/ảnh · giữ hạn mức kế hoạch`));
      const settings = mailElement('a', 'mail-task-link', 'Xem cấu hình model ảnh →');
      settings.href = `/companies/${mount.dataset.company}/settings#models`;
      card.append(settings);
      return card;
    }
    if (report.type === 'request_recovery') {
      for (const [icon, label, value] of [
        ['🛠', 'Giám sát', report.label], ['🤖', 'Model', report.model],
        report.output_tokens ? ['🎛', 'Hạn mức token', report.granted_tokens ? `${report.output_tokens.toLocaleString('vi-VN')} → ${report.granted_tokens.toLocaleString('vi-VN')}` : report.output_tokens.toLocaleString('vi-VN')]
          : ['💰', 'Ngân sách đã trả lại', report.released_usd == null ? 'Chờ xác minh' : `$${Number(report.released_usd).toFixed(6)}`],
      ]) {
        const item = mailElement('div', 'mail-report-metric');
        item.append(mailElement('span', '', icon), mailElement('strong', '', value), mailElement('small', '', label));
        metrics.append(item);
      }
      card.append(metrics);
      if (report.output_tokens) {
        const settings = mailElement('a', 'mail-task-link', 'Đổi model phòng ban →');
        settings.href = `/companies/${mount.dataset.company}/settings#departments`;
        const key = mailElement('a', 'mail-task-link', 'API key & hạn mức token →');
        key.href = `/companies/${mount.dataset.company}/settings#models`;
        card.append(settings, key);
      }
      if (report.retry_at) {
        const time = new Date(report.retry_at.replace(' ', 'T') + 'Z').toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh' });
        card.append(mailElement('p', '', `⏱ Thử lại sớm nhất: ${time} (giờ Việt Nam)`));
      }
      return card;
    }
    for (const [icon, label, value] of [
      ['👥', 'Nhân sự', report.totals.staff], ['💼', 'Đang làm', report.totals.busy],
      ['✅', 'Đã duyệt', report.totals.completed], ['🏦', 'Dư nợ', `${report.totals.debt} xu`],
    ]) {
      const item = mailElement('div', 'mail-report-metric');
      item.append(mailElement('span', '', icon), mailElement('strong', '', String(value)), mailElement('small', '', label));
      metrics.append(item);
    }
    card.append(metrics, mailElement('h4', '', 'Tiến độ theo phòng ban'));
    const maxCompleted = Math.max(1, ...report.departments.map((room) => room.completed));
    for (const room of report.departments) {
      const row = mailElement('div', 'mail-chart-row');
      const heading = mailElement('div', 'mail-chart-heading');
      heading.append(mailElement('strong', '', room.name),
        mailElement('small', '', `${room.busy}/${room.staff} đang làm · ${room.completed} việc duyệt`));
      const progress = mailElement('div', 'mail-chart-track');
      const busy = mailElement('span', 'mail-chart-bar busy');
      busy.style.width = `${room.staff ? Math.max(0, Math.min(100, room.busy / room.staff * 100)) : 0}%`;
      progress.append(busy);
      const completedTrack = mailElement('div', 'mail-chart-track completed');
      const completed = mailElement('span', 'mail-chart-bar completed');
      completed.style.width = `${Math.max(0, Math.min(100, room.completed / maxCompleted * 100))}%`;
      completedTrack.append(completed);
      row.append(heading, progress, completedTrack);
      card.append(row);
    }
    const legend = mailElement('div', 'mail-chart-legend');
    legend.append(mailElement('span', 'busy', '■ Đang làm / nhân sự'),
      mailElement('span', 'completed', '■ Việc đã duyệt / phòng nhiều nhất'));
    card.append(legend);
    if (report.top_agents?.length) {
      card.append(mailElement('h4', '', 'Nhân sự nổi bật'));
      const people = mailElement('div', 'mail-top-agents');
      for (const agent of report.top_agents) {
        const item = mailElement('div', 'mail-top-agent');
        item.append(mailElement('strong', '', agent.name),
          mailElement('small', '', `B${agent.level} · ${agent.completed} việc · ${agent.rating ?? '—'}/5`));
        people.append(item);
      }
      card.append(people);
    }
    return card;
  }
  function renderMailbox() {
    updateMailCount();
    const query = mailSearch.value.trim().toLocaleLowerCase('vi');
    const shown = mailboxMails.filter((mail) => (mailFilter !== 'unread' || mailUnread(mail))
      && (mailFilter !== 'replied' || mail.replies.some((reply) => reply.kind === 'owner_reply'))
      && `${mail.sender} ${mail.subject} ${mail.body}`.toLocaleLowerCase('vi').includes(query));
    if (!shown.some((mail) => mail.id === selectedMailId)) selectedMailId = shown[0]?.id || null;
    mailList.replaceChildren();
    if (!shown.length) mailList.append(mailElement('p', 'muted', mailboxMails.length ? 'Không có thư phù hợp.' : 'Hộp thư trống.'));
    for (const mail of shown) {
      const item = mailElement('button', `mailbox-item ${mailUnread(mail) ? 'unread' : ''} ${selectedMailId === mail.id ? 'selected' : ''}`);
      item.type = 'button'; item.setAttribute('aria-current', selectedMailId === mail.id ? 'true' : 'false');
      item.append(mailElement('span', 'mailbox-item-icon', mailIcons[mail.kind] || '✉'));
      const copy = mailElement('span', 'mailbox-item-copy');
      copy.append(mailElement('strong', '', mail.subject), mailElement('small', '', mail.sender),
        mailElement('span', '', mail.body.slice(0, 90)));
      item.append(copy);
      item.addEventListener('click', () => { selectedMailId = mail.id; renderMailbox(); markMailRead(mail); });
      mailList.append(item);
    }
    const selected = mailboxMails.find((mail) => mail.id === selectedMailId);
    mailDetail.replaceChildren();
    if (!selected) { mailDetail.append(mailElement('p', 'muted', 'Chọn thư để xem và trả lời.')); return; }
    const header = mailElement('div', 'mail-detail-header');
    header.append(mailElement('span', 'mail-detail-icon', mailIcons[selected.kind] || '✉'),
      mailElement('strong', '', selected.subject));
    mailDetail.append(header, mailElement('small', 'mail-detail-meta', `${selected.sender} · ${mailTime(selected.created_at)}`));
    if (!mailUnread(selected)) {
      const remove = mailElement('button', 'mail-delete-button', 'Xóa thư đã đọc');
      remove.type = 'button';
      remove.addEventListener('click', async () => {
        if (!window.confirm('Xóa chuỗi thư đã đọc này? Công việc và biên nhận vẫn được lưu.')) return;
        remove.disabled = true;
        try {
          const response = await fetch(`/companies/${mount.dataset.company}/mailbox/${selected.id}/delete`, {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: new URLSearchParams({ csrf: mount.dataset.csrf }),
          });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          mailboxSnapshot = '';
          await refreshMailbox();
        } catch (error) {
          remove.disabled = false;
          remove.textContent = `Xóa thất bại: ${error.message}`;
        }
      });
      mailDetail.append(remove);
    }
    if (selected.report) mailDetail.append(renderMailReport(selected.report));
    mailDetail.append(mailElement('p', 'mail-detail-body', selected.body));
    if (selected.task_id || selected.job_id) {
      mailDetail.append(mailElement('p', 'mail-task-status', office.ui.workLabels[selected.workflow_status || selected.task_status] || ''),
        mailWorkLink(selected, selected.sender_agent_id));
    }
    if (selected.replies.length) {
      mailDetail.append(mailElement('h4', 'mail-thread-title', `Trao đổi · ${selected.replies.length} thư`));
      for (const reply of selected.replies) {
        const item = mailElement('article', `mail-thread-message ${reply.kind === 'owner_reply' ? 'own' : ''}`);
        item.append(mailElement('strong', '', `${mailIcons[reply.kind] || '✉'} ${reply.sender}`),
          mailElement('small', '', mailTime(reply.created_at)), mailElement('p', '', reply.body));
        if (reply.kind === 'owner_reply' && reply.task_status) {
          const status = office.ui.workLabels[reply.task_status] || reply.task_status;
          item.append(mailElement('small', 'mail-task-status', reply.task_error || status));
        }
        if (reply.task_id || reply.job_id) {
          item.append(mailWorkLink(reply, selected.sender_agent_id));
        }
        mailDetail.append(item);
      }
    }
    const inputAnswered = ['clarification', 'internal_clarification'].includes(selected.kind)
      && selected.replies.some((reply) => reply.kind === 'owner_reply');
    if (selected.kind === 'request_recovery') {
      mailDetail.append(mailElement('p', 'muted', 'Báo cáo giám sát tự động. Mở công việc để xem tiến độ hoặc bổ sung bằng chứng.'));
    } else if (selected.kind === 'draft' && selected.job_id) {
      mailDetail.append(mailElement('p', 'muted', 'Mở công việc để duyệt hoặc yêu cầu sửa đúng phiên bản. Trạng thái phía trên là trạng thái hiện tại trong workflow.'));
    } else if (inputAnswered) {
      mailDetail.append(mailElement('p', 'muted', 'Đã gửi bổ sung. Mở công việc để theo dõi kết quả tiếp theo.'));
    } else if (selected.sender_agent_id && selected.sender_status === 'active') {
      const form = mailElement('form', 'mail-reply-form');
      const label = mailElement('label', '', `Trả lời ${selected.sender}`);
      const message = mailElement('textarea');
      message.name = 'body'; message.rows = 3; message.maxLength = 4000; message.required = true;
      message.placeholder = 'Viết yêu cầu, câu hỏi hoặc góp ý cho nhân viên…';
      label.append(message);
      if (selected.kind === 'internal_clarification' && Array.isArray(selected.options)) {
        const choices = mailElement('div', 'mail-reply-options');
        for (const option of selected.options.slice(0, 3)) {
          if (typeof option !== 'string' || !option.trim()) continue;
          const choice = mailElement('button', 'secondary-button', option);
          choice.type = 'button';
          choice.addEventListener('click', () => { message.value = option; message.focus(); });
          choices.append(choice);
        }
        label.append(choices);
      }
      const button = mailElement('button', '', selected.kind === 'clarification' ? '↩ Gửi bổ sung & tiếp tục công việc' : '↩ Gửi trả lời & giao việc');
      button.type = 'submit';
      const status = mailElement('p', 'mail-reply-status'); status.setAttribute('role', 'status');
      form.append(label, button, status);
      form.addEventListener('submit', async (event) => {
        event.preventDefault(); button.disabled = true;
        try {
          const response = await fetch(`/companies/${mount.dataset.company}/mailbox/${selected.id}/reply`, {
            method: 'POST', credentials: 'same-origin',
            headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
            body: new URLSearchParams({ csrf: mount.dataset.csrf, body: message.value }),
          });
          if (!response.ok) {
            const failure = await response.json().catch(() => ({}));
            throw new Error(failure.error || `HTTP ${response.status}`);
          }
          // A successful reply is no longer a draft. Otherwise an older poll
          // can finish first and the draft guard hides the saved reply forever.
          message.value = '';
          await refreshMailbox();
        } catch (error) { status.textContent = `Chưa gửi được thư: ${error.message}`; }
        finally { button.disabled = false; }
      });
      mailDetail.append(form);
    } else mailDetail.append(mailElement('p', 'muted', 'Thư này không có nhân sự đang hoạt động để nhận trả lời.'));
  }
  async function markMailRead(mail) {
    if (!mailUnread(mail) || office.dock.dock.hidden || !office.dock.dock.classList.contains('mail-open') || document.hidden) return;
    try {
      const response = await fetch(`/companies/${mount.dataset.company}/mailbox/${mail.id}/read`, {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
        body: new URLSearchParams({ csrf: mount.dataset.csrf }),
      });
      if (response.ok) {
        mail.is_read = 1;
        for (const reply of mail.replies) reply.is_read = 1;
        renderMailbox();
        document.dispatchEvent(new Event('mailbox-changed'));
      }
    } catch (_) { /* Giữ thư chưa đọc để thử lại khi mở lần sau. */ }
  }
  function refreshMailbox() {
    if (!refreshPromise) refreshPromise = pollMailbox().finally(() => { refreshPromise = null; });
    return refreshPromise;
  }
  async function pollMailbox() {
    try {
      const response = await fetch(`/companies/${mount.dataset.company}/mailbox.json`, { credentials: 'same-origin' });
      if (!response.ok) return;
      const result = await response.json();
      const snapshot = JSON.stringify(result.mails);
      if (snapshot === mailboxSnapshot) {
        const selected = mailboxMails.find((mail) => mail.id === selectedMailId);
        if (selected) markMailRead(selected);
        return;
      }
      mailboxMails = result.mails;
      updateMailCount();
      // New background mail must not erase an unfinished reply.
      const draft = mailDetail.querySelector('textarea');
      if (draft?.value && !mailDetail.querySelector('button[type="submit"]')?.disabled) return;
      mailboxSnapshot = snapshot;
      if (!mailboxMails.some((mail) => mail.id === selectedMailId)) selectedMailId = mailboxMails[0]?.id || null;
      renderMailbox();
      const selected = mailboxMails.find((mail) => mail.id === selectedMailId);
      if (selected) markMailRead(selected);
    } catch (_) { mailList.textContent = 'Chưa tải được Mailbox.'; }
  }
  mailSearch.addEventListener('input', renderMailbox);
  document.getElementById('office-mail-refresh').addEventListener('click', refreshMailbox);
  mount.querySelectorAll('[data-mail-filter]').forEach((button) => button.addEventListener('click', () => {
    mailFilter = button.dataset.mailFilter;
    mount.querySelectorAll('[data-mail-filter]').forEach((item) => item.classList.toggle('active', item === button));
    renderMailbox();
  }));
  installSociety(mount);
  return { refreshMailbox };
}
