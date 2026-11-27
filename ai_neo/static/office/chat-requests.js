// A lost HTTP response never replays inference: follow the durable receipt.
const pause = ms => new Promise(resolve => setTimeout(resolve, ms));

async function jsonRequest(url, options = {}) {
  const response = await fetch(url, {
    credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(15000), ...options,
  });
  let data = {};
  if (response.headers.get('content-type')?.includes('application/json')) data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || (response.status >= 500
      ? 'Web hoặc proxy đang tạm thời không phản hồi.' : `Yêu cầu chưa thành công (HTTP ${response.status}).`));
    error.status = response.status;
    throw error;
  }
  if (!data.status && !data.answer) throw new Error('Cần tải lại trang và đăng nhập để tiếp tục cuộc trò chuyện.');
  return data;
}

export async function followChat(base, requestId, { message, csrf, resume = false, onProgress = () => {}, delay = pause } = {}) {
  const receipt = `${base}/chat/requests/${encodeURIComponent(requestId)}.json`;
  let result = null;
  if (!resume) {
    try {
      result = await jsonRequest(`${base}/chat`, {
        method: 'POST', body: new URLSearchParams({ csrf, message, request_id: requestId }),
      });
    } catch (error) {
      if (error.status && error.status < 500) throw error;
      onProgress('recovering', 'Đang tìm lại trạng thái tin nhắn đã gửi…');
      // The proxy may lose the POST response after the database committed it.
      // Only GET is retried automatically, always using the same request ID.
    }
  }
  const deadline = Date.now() + 12 * 60 * 1000;
  let failures = 0;
  while (Date.now() < deadline) {
    if (result) {
      if (result.status === 'complete' || result.answer) return result;
      if (result.status === 'error') throw new Error(result.error || 'Model chưa trả lời được. Tin nhắn vẫn được lưu.');
      if (!['queued', 'pending'].includes(result.status)) throw new Error('Trạng thái chat chưa hợp lệ; hãy tải lại lịch sử.');
      onProgress(result.status, result.status === 'queued'
        ? 'Đã lưu tin nhắn · đang chờ đến lượt…' : 'Nhân viên đang soạn câu trả lời…');
      await delay(2000);
    }
    try {
      result = await jsonRequest(receipt);
      failures = 0;
    } catch (error) {
      if (error.status && error.status < 500) {
        if (error.status === 404) throw new Error('Chưa tìm thấy biên nhận. Bấm Thử lại để gửi lại đúng tin nhắn này.');
        throw error;
      }
      if (++failures >= 6) throw new Error('Mất kết nối với web. Tin nhắn có thể vẫn đang xử lý; mở lại lịch sử để theo dõi.');
      onProgress('recovering', 'Kết nối gián đoạn · đang lấy lại trạng thái, không gửi trùng tin nhắn…');
      result = null;
      await delay(Math.min(10000, failures * 2000));
    }
  }
  throw new Error('Tin nhắn vẫn được lưu. Hãy kiểm tra worker và mở lại lịch sử để xem trạng thái.');
}
