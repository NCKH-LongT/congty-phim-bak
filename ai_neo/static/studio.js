// Estimation only: no model calls, saves or payments happen on this page without submitting a form.
function enhanceBudgets() {
for (const panel of document.querySelectorAll('.budget-estimator')) {
  if (panel.dataset.bound) continue;
  panel.dataset.bound = '1';
  const form = panel.closest('form');
  const output = panel.querySelector('output');
  const button = panel.querySelector('[data-apply-budget]');
  let suggestion = null;
  function calculate() {
    const entries = [...panel.querySelectorAll('[data-estimate]')];
    const attempts = form.elements.max_attempts;
    if (entries.some(input => input.value === '' || !input.checkValidity()) || !attempts.checkValidity() || !attempts.value) {
      output.textContent = 'Nhập các giả định và số lượt thử hợp lệ để tính dự toán.';
      button.disabled = true;
      return;
    }
    const value = Object.fromEntries(entries.map(input => [input.dataset.estimate, Number(input.value)]));
    const round = x => Math.ceil((x - 1e-10) * 100) / 100;
    const text = round(Number(panel.dataset.textCost) * Number(attempts.value) + (panel.dataset.unknown === '1' ? 2 : 0));
    const image = round(value.images * value.imageRate * Number(attempts.value));
    const video = round(value.seconds * value.videoRate * Number(attempts.value));
    const post = round(value.post);
    const reserve = round((text + image + video + post) * value.contingency / 100);
    suggestion = { text, image, video, post, reserve };
    button.disabled = Object.values(suggestion).some(x => !Number.isFinite(x) || x > 10000);
    output.textContent = button.disabled ? 'Dự toán vượt 10.000 USD / mục. Điều chỉnh quy mô hoặc chia thành nhiều dự án.' :
      `Gợi ý: $${(text + image + video + post + reserve).toFixed(2)} USD · Văn bản $${text.toFixed(2)} · Ảnh $${image.toFixed(2)} · Video $${video.toFixed(2)} · Hậu kỳ $${post.toFixed(2)} · Dự phòng $${reserve.toFixed(2)}`;
  }
  form.addEventListener('input', calculate);
  button.addEventListener('click', () => {
    calculate();
    if (button.disabled) return;
    for (const [key, amount] of Object.entries(suggestion)) form.elements[key].value = String(amount);
    output.textContent += ' — Đã điền, chưa lưu.';
  });
  calculate();
}
}
enhanceBudgets();
document.addEventListener('workspace:render', enhanceBudgets);
