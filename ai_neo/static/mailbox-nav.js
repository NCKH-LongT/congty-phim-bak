// Keep every company mailbox badge current without fetching mail bodies.
let mailboxCountRequest = null;

async function refreshMailboxCounts() {
  if (document.hidden || mailboxCountRequest) return mailboxCountRequest;
  mailboxCountRequest = (async () => {
    try {
      const response = await fetch('/account/mailbox-counts.json', { credentials: 'same-origin', cache: 'no-store' });
      if (!response.ok) return;
      const { counts } = await response.json();
      document.querySelectorAll('[data-mailbox-count]').forEach((badge) => {
        const count = Math.max(0, Number(counts[badge.dataset.mailboxCount]) || 0);
        badge.textContent = count > 99 ? '99+' : String(count);
        badge.hidden = count === 0;
        badge.setAttribute('aria-label', `${count} thư chưa đọc`);
      });
    } catch (_) { /* Giữ số gần nhất khi mất kết nối. */ }
  })().finally(() => { mailboxCountRequest = null; });
  return mailboxCountRequest;
}

refreshMailboxCounts();
setInterval(refreshMailboxCounts, 20000);
window.addEventListener('focus', refreshMailboxCounts);
document.addEventListener('visibilitychange', refreshMailboxCounts);
document.addEventListener('mailbox-changed', refreshMailboxCounts);
