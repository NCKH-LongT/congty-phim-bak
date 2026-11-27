const element = (tag, className = '', text) => {
  const node = document.createElement(tag); node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};
const coins = value => `${Number(value || 0).toLocaleString('vi-VN')} xu`;
const dateTime = value => new Date(value * 1000).toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short', timeStyle: 'short' });
const places = ['🧋 Trà sữa', '🍜 Bún riêu', '🍲 Hủ tiếu', '🎮 Vui chơi'];
const button = (text, action) => {
  const node = element('button', 'secondary-button small-button', text); node.type = 'button';
  node.addEventListener('click', action); return node;
};
export function financeCard(cash) {
  const card = element('div', 'society-finance');
  const metrics = element('div', 'society-metrics');
  for (const [icon, label, key] of [['🪙','Đã phát hành','issued'], ['🔄','Đang lưu thông','circulating'], ['↩','Về hệ thống','returned'], ['🏦','Dư nợ','debt']]) {
    const metric = element('div', 'society-metric');
    metric.append(element('small','',`${icon} ${label}`), element('strong','',coins(cash[key]))); metrics.append(metric);
  }
  card.append(metrics);
  const chart = element('div', 'society-money-bar'); chart.setAttribute('role','img');
  chart.setAttribute('aria-label', `Phân bố xu: ví nhân viên ${cash.employee_wallets}, ví quán ${cash.shop_wallets}, về hệ thống ${cash.returned}`);
  for (const [key, className, label] of [['employee_wallets','employee','Ví nhân viên'], ['shop_wallets','shop','Ví quán'], ['returned','system','Về hệ thống']]) {
    const bar = element('span', className); bar.style.width = `${Math.max(0, Math.min(100, 100 * cash[key] / Math.max(1, cash.issued)))}%`;
    bar.title = `${label}: ${coins(cash[key])}`; chart.append(bar);
  }
  card.append(chart, element('p','society-legend',`🟩 Ví nhân viên ${coins(cash.employee_wallets)} · 🟦 Ví quán ${coins(cash.shop_wallets)} · 🟨 Về hệ thống ${coins(cash.returned)}`),
    element('p','muted',`Phát hành = lưu thông + về hệ thống. Đối soát lệch ${coins(cash.difference)}. Ví nhân viên gồm ${coins(cash.archived_wallets)} của nhân sự đã nghỉ.`));
  const details = element('details'); details.append(element('summary','','Chi tiết phát hành và chi tiêu'),
    element('p','',`Trả lương: ${coins(cash.salary)} · Cho vay: ${coins(cash.loans)} · Trả nợ: ${coins(cash.repayments)} · Mua sắm: ${coins(cash.purchases)}.`));
  card.append(details); return card;
}
export function installSociety(mount) {
  const form = mount.querySelector('#office-schedule-form');
  const status = mount.querySelector('#society-status');
  const scheduleStatus = mount.querySelector('#schedule-status');
  const base = `/companies/${mount.dataset.company}`;
  let refreshing = false, refreshAgain = false;
  async function post(action, values) {
    const response = await fetch(`${base}/schedules/${action}`, { method:'POST', credentials:'same-origin',
      body: new URLSearchParams({ ...values, csrf:mount.dataset.csrf }) });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(data.error || `HTTP ${response.status}`); return data;
  }
  function formMode() {
    const work = form.elements.kind.value === 'work';
    form.elements.agent_id.disabled = !work; form.elements.agent_id.required = work;
    form.elements.brief.disabled = !work; form.elements.brief.required = work;
    const daily = form.elements.cadence.value === 'daily';
    mount.querySelector('#schedule-time-label').hidden = !daily;
    mount.querySelector('#schedule-interval-label').hidden = daily;
  }
  function reset() { form.reset(); form.elements.id.value = ''; formMode(); scheduleStatus.textContent = ''; }
  form.addEventListener('change', formMode);
  mount.querySelector('#schedule-reset').addEventListener('click', reset);
  form.addEventListener('submit', async event => {
    event.preventDefault(); const submit = form.querySelector('button'); submit.disabled = true;
    try { await post('save', Object.fromEntries(new FormData(form))); reset(); scheduleStatus.textContent = 'Đã lưu lịch. Xem lần chạy tiếp theo ở bên dưới.'; await refresh(); }
    catch (error) { scheduleStatus.textContent = error.message; }
    finally { submit.disabled = false; }
  });
  function render(data) {
    const finance = financeCard(data.cash);
    if (data.daily.length) {
      finance.append(element('h4','','Phát hành / chi tiêu · 7 ngày có giao dịch gần nhất'));
      const max = Math.max(1, ...data.daily.flatMap(row => [row.issued,row.spent]));
      for (const day of data.daily) {
        const row = element('div','society-daily'); row.append(element('small','',day.day));
        for (const [key,label] of [['issued','Phát hành'],['spent','Chi tiêu']]) {
          const line = element('div','society-chart-line');
          line.append(element('span','',`${label}: ${coins(day[key])}`));
          const track = element('div',`society-chart-track ${key}`); const bar = element('span');
          bar.style.width = `${100 * day[key] / max}%`; track.append(bar); line.append(track); row.append(line);
        }
        finance.append(row);
      }
    }
    mount.querySelector('#society-finance').replaceChildren(finance);
    const shops = mount.querySelector('#society-shops'); shops.replaceChildren();
    for (const shop of data.shops) {
      const card = element('article','society-shop');
      card.append(element('h4','',`${places[shop.place]} · ${shop.name}`),
        element('p','',`🪙 ${coins(shop.balance)} · 👥 ${shop.customers} lượt · ⭐ ${shop.rating ?? '—'}/5`),
        element('p','muted',`Chất lượng ${shop.quality}/100 · ${shop.service_seconds}s/lượt · ${shop.complaints} phản hồi cần cải thiện`),
        element('p','society-decision',shop.decision));
      if (shop.promo_until > Date.now()/1000) card.append(element('p','society-promo',`Giảm ${shop.discount} xu đến ${dateTime(shop.promo_until)}`));
      const list = element('ul','society-menu');
      for (const item of data.menu.filter(item => item.place === shop.place)) {
        const row = element('li'); row.append(element('span','',item.name), element('strong','',coins(item.sale_price)),
          element('small','muted',`🍽 −${item.hunger} đói · 🙂 +${item.mood} nếu hài lòng`)); list.append(row);
      }
      card.append(list); shops.append(card);
    }
    const receipts = mount.querySelector('#society-receipts'); receipts.replaceChildren();
    if (!data.receipts.length) receipts.append(element('p','muted','Chưa có lượt mua hoàn tất. Nhân viên chọn quán theo nhu cầu và túi tiền.'));
    for (const receipt of data.receipts) {
      const row = element('div','society-receipt'); row.append(element('strong','',`${receipt.customer} · ${receipt.item_name}`),
        element('small','',`${'⭐'.repeat(receipt.rating)} · ${coins(receipt.price)} · đợi ${receipt.wait_seconds}s · ${dateTime(receipt.created_at)}`),
        element('p','society-review',receipt.review_text || receipt.complaint || 'Lượt cũ chỉ lưu điểm đánh giá, chưa có lời nhận xét.'));
      if (receipt.feedback_labels?.length) row.append(element('small','society-feedback',`💡 ${receipt.feedback_labels.join(' · ')}`));
      if (receipt.vendor_reply) row.append(element('p','society-reply',`↳ ${receipt.vendor_name}: ${receipt.vendor_reply}`));
      if (receipt.business_response) {
        row.append(element('p','society-followup',`🏪 Quán đã xem · ${dateTime(receipt.reviewed_at)}: ${receipt.business_response}`));
      } else {
        row.append(element('small','muted','⏳ Chủ quán sẽ xem góp ý trong lượt kiểm tra tiếp theo.'));
      }
      receipts.append(row);
    }
    const schedules = mount.querySelector('#society-schedules'); schedules.replaceChildren();
    for (const schedule of data.schedules) {
      const row = element('article','society-schedule');
      row.append(element('strong','',`${schedule.enabled ? '🟢' : '⏸'} ${schedule.title}`),
        element('p','muted',`${schedule.kind === 'finance' ? 'Báo cáo tài chính' : schedule.agent_name || 'Chưa có nhân viên'} · ${schedule.cadence === 'daily' ? `Mỗi ngày ${schedule.local_time}` : `Mỗi ${schedule.interval_minutes} phút`}`),
        element('p','',schedule.enabled ? `Lần tới: ${dateTime(schedule.next_run)}` : 'Đã tạm dừng'));
      const actions = element('div','society-actions');
      actions.append(button('Sửa', () => {
        for (const name of ['id','title','brief','kind','agent_id','cadence','interval_minutes','local_time']) form.elements[name].value = schedule[name] ?? '';
        formMode(); scheduleStatus.textContent = `Đang sửa: ${schedule.title}`; form.scrollIntoView({block:'nearest'}); form.elements.title.focus();
      }), button(schedule.enabled ? 'Tạm dừng' : 'Tiếp tục', async event => {
        const target = event.currentTarget; target.disabled = true;
        try { await post('toggle',{ id:schedule.id, enabled:schedule.enabled ? '0':'1' }); await refresh(); }
        catch (error) { scheduleStatus.textContent = error.message; target.disabled = false; }
      }));
      row.append(actions); schedules.append(row);
    }
    if (!data.schedules.length) schedules.append(element('p','muted','Chưa có lịch. Tạo lịch đầu tiên ở trên.'));
    const runs = mount.querySelector('#society-runs'); runs.replaceChildren();
    if (!data.runs.length) runs.append(element('p','muted','Lịch sử sẽ xuất hiện khi tới giờ chạy.'));
    for (const run of data.runs) {
      const row = element('div','society-receipt');
      row.append(element('strong','',`${{queued:'📥',reported:'✉',skipped:'⏭'}[run.status] || '•'} ${run.title}`),
        element('small','',dateTime(run.created_at)), element('p','muted',run.detail));
      if (run.task_id) { const link = element('a','','Xem công việc →'); link.href = `${base}/tasks/${encodeURIComponent(run.task_id)}`; row.append(link); }
      runs.append(row);
    }
  }
  async function refresh() {
    if (refreshing) { refreshAgain = true; return; } refreshing = true;
    try {
      const response = await fetch(`${base}/world.json`, {credentials:'same-origin'});
      if (!response.ok) throw Error(`HTTP ${response.status}`);
      render(await response.json()); status.textContent = `Cập nhật ${dateTime(Date.now()/1000)}`;
    } catch (error) { status.textContent = scheduleStatus.textContent = `Không tải được số liệu: ${error.message}`; }
    finally { refreshing = false; if (refreshAgain) { refreshAgain = false; refresh(); } }
  }
  mount.querySelector('#society-refresh').addEventListener('click', refresh);
  mount.addEventListener('society-open', refresh);
  setInterval(() => {
    if (!document.hidden && !mount.querySelector('#office-dock').hidden && ['market','schedule'].some(tab => !mount.querySelector(`[data-office-panel="${tab}"]`).hidden)) refresh();
  }, 15000);
  formMode();
}
