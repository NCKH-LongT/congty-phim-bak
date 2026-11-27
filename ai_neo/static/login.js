/* Turnstile UI only; the server verifies every submitted token. */
(() => {
  const form = document.getElementById('login-form');
  const widget = document.getElementById('login-captcha');
  if (!form || !widget) return;
  const submit = document.getElementById('login-submit');
  const status = document.getElementById('captcha-status');
  const retry = document.getElementById('captcha-retry');
  let widgetId, ready = false;
  const pending = (message) => {
    ready = false; submit.disabled = true; status.textContent = message;
  };
  window.liemTurnstileReady = () => {
    if (widgetId !== undefined) return;
    widgetId = window.turnstile.render(widget, {
      sitekey: widget.dataset.sitekey, action: 'login', cData: widget.dataset.context,
      theme: 'dark', size: widget.clientWidth < 300 ? 'compact' : 'flexible', language: 'vi',
      callback: () => { ready = true; submit.disabled = false; status.textContent = 'Đã xác minh. Bạn có thể đăng nhập.'; },
      'expired-callback': () => pending('Xác minh đã hết hạn. Đang xác minh lại…'),
      'timeout-callback': () => pending('Xác minh chưa hoàn tất. Bấm “Thử xác minh lại”.'),
      'error-callback': () => {
        pending('Không tải được xác minh. Kiểm tra kết nối hoặc bấm “Thử xác minh lại”.');
        return true;
      },
    });
  };
  retry.addEventListener('click', () => {
    pending('Đang xác minh lại…');
    if (window.turnstile && widgetId !== undefined) window.turnstile.reset(widgetId);
    else window.location.reload();
  });
  form.addEventListener('submit', (event) => {
    if (!ready) { event.preventDefault(); return; }
    ready = false;
    submit.disabled = true;
    status.textContent = 'Đang kiểm tra đăng nhập…';
  });
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) retry.click();
  });
  setTimeout(() => {
    if (!window.turnstile) pending('Chưa tải được dịch vụ xác minh. Kiểm tra kết nối và thử lại.');
  }, 15000);
})();
