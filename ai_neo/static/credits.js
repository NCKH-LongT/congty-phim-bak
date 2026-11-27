// Read-only wallet updates. A browser return URL never grants credit.
(() => {
  const labels = {creating: 'Đang tạo đơn', pending: 'Chờ thanh toán', uncertain: 'Cần đối soát',
    paid: 'Đã nạp', cancelled: 'Đã hủy', expired: 'Hết hạn', closed: 'Ngừng theo dõi tự động'};
  async function refresh() {
    if (document.hidden) return;
    try {
      const response = await fetch('/account/credits/status', {credentials: 'same-origin', cache: 'no-store'});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) return;
      const data = await response.json();
      document.querySelectorAll('[data-credit]').forEach(el => { el.textContent = Number(data[el.dataset.credit]).toLocaleString('vi-VN'); });
      data.topups.forEach(order => {
        const el = document.querySelector(`[data-order="${CSS.escape(order.id)}"]`);
        if (el) el.textContent = labels[order.status] || order.status;
      });
      const body = document.getElementById('credit-ledger');
      if (body) body.replaceChildren(...data.ledger.map(row => {
        const tr = document.createElement('tr');
        [row.created_at, row.description, row.amount, row.held_delta].forEach(value => {
          const td = document.createElement('td'); td.textContent = String(value); tr.append(td);
        });
        return tr;
      }));
    } catch { /* Keep the last verified balance visible; retry on the next tick. */ }
  }
  setInterval(refresh, 8000);
  window.addEventListener('focus', refresh);
})();
