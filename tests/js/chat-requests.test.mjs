import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

const source = await readFile(new URL('../../ai_neo/static/office/chat-requests.js', import.meta.url), 'utf8');
const { followChat } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
const json = data => new Response(JSON.stringify(data), { headers: { 'content-type': 'application/json' } });
const gateway = code => new Response('<html>Gateway unavailable</html>', { status: code, headers: { 'content-type': 'text/html' } });
const originalFetch = globalThis.fetch;
const options = { csrf: 'csrf', message: 'Bạn có nhớ tôi không?', delay: async () => {} };

async function scenario(responses, run) {
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url, ...init });
    assert(responses.length, 'Unexpected request');
    const result = responses.shift();
    if (result instanceof Error) throw result;
    return result;
  };
  try { await run(calls); }
  finally { globalThis.fetch = originalFetch; }
  assert.equal(responses.length, 0, 'Expected response was not consumed');
}

await scenario([gateway(504), json({ status: 'queued' }), gateway(502),
  json({ status: 'pending' }), json({ status: 'complete', answer: 'Mình nhớ.' })], async calls => {
  const progress = [];
  const result = await followChat('/agents/an', 'request-123', { ...options, onProgress: s => progress.push(s) });
  assert.equal(result.answer, 'Mình nhớ.');
  assert.equal(calls.filter(c => c.method === 'POST').length, 1, 'Lost POST must not replay model calls');
  assert.equal(calls[0].body.get('request_id'), 'request-123');
  assert(calls.slice(1).every(c => c.url === '/agents/an/chat/requests/request-123.json'));
  assert(progress.includes('recovering') && progress.includes('pending'));
});

await scenario([json({ status: 'pending' }), json({ status: 'complete', answer: 'Đã lưu.' })], async calls => {
  await followChat('/agents/an', 'request-123', { ...options, resume: true });
  assert(calls.every(c => !c.method), 'Restoring a dialog must only read receipts');
});

await scenario([json({ status: 'queued' }), json({ status: 'error', error: 'Model phản hồi quá chậm.' })], async () => {
  await assert.rejects(followChat('/agents/an', 'request-123', options), /Model phản hồi quá chậm/);
});

await scenario([new TypeError('Network lost'), new Response('', { status: 404 })], async calls => {
  await assert.rejects(followChat('/agents/an', 'request-123', options), /Bấm Thử lại/);
  assert.equal(calls.filter(c => c.method === 'POST').length, 1);
});

await scenario([new Response('', { status: 401 })], async calls => {
  await assert.rejects(followChat('/agents/an', 'request-123', { ...options, resume: true }), /401/);
  assert.equal(calls.length, 1);
});

await scenario(Array.from({ length: 6 }, () => gateway(502)), async () => {
  await assert.rejects(followChat('/agents/an', 'request-123', { ...options, resume: true }), /Mất kết nối/);
});

console.log('Chat receipts: gateway recovery, reload, idempotency and error handling OK');
