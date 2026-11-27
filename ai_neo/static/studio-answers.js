// Enhance ordinary HTML forms; answers are resolved and validated on the server.
function enhanceAnswers() {
for (const form of document.querySelectorAll('.clarification-form')) {
  if (form.dataset.bound) continue;
  form.dataset.bound = '1';
  const questions = [...form.querySelectorAll('.clarification-question')];
  const progress = form.querySelector('.clarification-progress');
  function refresh() {
    let completed = 0;
    for (const question of questions) {
      const selected = question.querySelector('input[type=radio]:checked');
      const label = question.querySelector('.clarification-other');
      const input = label.querySelector('textarea');
      const other = selected?.value === 'other';
      label.hidden = !other;
      input.disabled = !other;
      input.required = other;
      if (selected && (!other || input.value.trim())) completed += 1;
    }
    progress.textContent = questions.length ? `Đã trả lời ${completed}/${questions.length} mục · Chưa gửi` : '';
  }
  form.addEventListener('change', refresh);
  form.addEventListener('input', refresh);
  refresh();
}
}
enhanceAnswers();
window.addEventListener('pageshow', enhanceAnswers);
document.addEventListener('workspace:render', enhanceAnswers);
