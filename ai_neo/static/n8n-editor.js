/* The server verifies the token and binds the short grant to the admin session. */
(() => {
  const form = document.getElementById('n8n-unlock-form');
  const widget = document.getElementById('n8n-captcha');
  if (!form || !widget) return;
  const submit = document.getElementById('n8n-unlock-submit');
  const status = document.getElementById('n8n-captcha-status');
  let widgetId;
  let ready = false;
  const pending = (message) => {
    ready = false;
    submit.disabled = true;
    status.textContent = message;
  };
  window.liemTurnstileReady = () => {
    if (widgetId !== undefined) return;
    widgetId = window.turnstile.render(widget, {
      sitekey: widget.dataset.sitekey,
      action: 'n8n_editor',
      cData: widget.dataset.context,
      theme: 'dark',
      language: 'vi',
      callback: () => {
        ready = true;
        submit.disabled = false;
        status.textContent = 'Đã xác minh. Bạn có thể mở editor.';
      },
      'expired-callback': () => pending('Xác minh đã hết hạn. Tải lại trang để thử tiếp.'),
      'error-callback': () => {
        pending('Không tải được Turnstile. Tải lại trang để thử tiếp.');
        return true;
      },
    });
  };
  form.addEventListener('submit', (event) => {
    if (!ready) event.preventDefault();
    else pending('Đang kiểm tra xác minh…');
  });
})();
