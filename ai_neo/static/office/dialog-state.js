// Shared DOM references and mutable state for the employee dialog.


export function createDialogState(office) {
  const dialog = document.getElementById('office-agent-dialog');
  const chatLog = document.getElementById('agent-chat-log');
  const chatForm = document.getElementById('agent-chat-form');
  const taskForm = document.getElementById('agent-task-form');
  const dialogStatus = document.getElementById('agent-dialog-status');
  const olderChats = document.getElementById('agent-chat-older');
  const personalityForm = document.getElementById('agent-personality-form');
  const journalDate = document.getElementById('agent-journal-date');
  office.ui.chatEpoch = 0;
  office.ui.chatCursor = null;
  office.ui.memoryEpoch = 0;
  const chatDrafts = new Map();
  const assetForm = document.getElementById('agent-asset-form');
  const assetUpload = document.getElementById('agent-asset-upload');
  const assetStatus = document.getElementById('agent-asset-status');
  office.ui.activeCharacter = null;
  office.ui.workSnapshot = '';
  office.ui.focusedWorkId = null;
  const taskLoads = new Map();
  const workLabels = { queued: '⏳ Đã nhận · chờ xử lý', running: '⚙️ Đang thực hiện',
    review: '📝 Có bản nháp · chờ bạn duyệt', error: '⚠️ Cần xử lý lỗi',
    waiting_input: '💬 Chờ bạn bổ sung', waiting_tool: '🛠 Chờ công cụ / file',
    waiting_model: '⚙ Chờ cấu hình model', blocked_budget: '⚠ Cần xử lý hạn mức', blocked: '⏳ Chờ bước trước',
    rejected: '⛔ Đã từ chối', done: '✅ Đã duyệt · đã trả lương', manual: '📌 Công việc minh họa' };
  return { dialog, chatLog, chatForm, taskForm, dialogStatus, olderChats, personalityForm, journalDate, chatDrafts, assetForm, assetUpload, assetStatus, taskLoads, workLabels };
}
