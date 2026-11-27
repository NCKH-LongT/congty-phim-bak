const board = document.getElementById('workflow-board');
if (board && window.Sortable) {
  const company = board.dataset.companyId;
  const csrf = board.dataset.csrf;
  const post = async (path, fields) => {
    const body = new URLSearchParams({ csrf, ...fields });
    const response = await fetch(path, { method: 'POST', credentials: 'same-origin', body });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
  };
  const notify = (message) => {
    const toast = document.createElement('div');
    toast.className = 'workflow-toast'; toast.textContent = message;
    document.body.append(toast);
    setTimeout(() => toast.remove(), 3500);
  };
  new window.Sortable(board, {
    animation: 170, draggable: '.workflow-column', handle: '.step-handle',
    onEnd: async () => {
      const order = [...board.querySelectorAll('.workflow-column')].map((column) => column.dataset.stepId).join(',');
      try {
        await post(`/companies/${company}/workflow/steps/order`, { order });
        notify('Đã lưu thứ tự bước');
      } catch {
        notify('Không lưu được thứ tự bước');
        location.reload();
      }
    },
  });
  board.querySelectorAll('.workflow-lane').forEach((lane) => {
    new window.Sortable(lane, {
      group: 'neo-workflow-jobs', animation: 160,
      draggable: '.workflow-card:not(.review):not(.running):not(.rejected):not(.done)',
      ghostClass: 'workflow-ghost',
      onAdd: (event) => event.to.querySelector('.lane-empty')?.remove(),
      onEnd: async (event) => {
        if (event.from === event.to) return;
        const job = event.item.dataset.jobId;
        const step = event.to.dataset.stepId;
        try {
          await post(`/companies/${company}/workflow/jobs/${job}/move`, { step_id: step });
          notify('Đã chuyển việc sang bước mới');
          location.reload();
        } catch {
          notify('Không chuyển được việc; hãy kiểm tra trạng thái');
          location.reload();
        }
      },
    });
  });
}
