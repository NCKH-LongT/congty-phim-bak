// A real browser is required: module loading, WebGL, DOM events and CSS all matter here.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const assert = require('node:assert/strict');
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'liem-office-browser-'));
const chrome = spawn(process.env.CHROME_BIN || 'google-chrome', [
  '--headless=new', '--password-store=basic', '--use-mock-keychain', '--no-sandbox',
  '--enable-unsafe-swiftshader', '--remote-allow-origins=*', '--remote-debugging-port=0',
  `--user-data-dir=${profile}`, '--window-size=1600,1000', 'about:blank',
], { stdio: 'ignore' });
let launchError, ws;
chrome.on('error', (error) => { launchError = error; });

(async () => {
  try {
    let port;
    for (let attempt = 0; attempt < 100; attempt++) {
      if (launchError) throw launchError;
      try {
        port = Number(fs.readFileSync(path.join(profile, 'DevToolsActivePort'), 'utf8').split('\n')[0]);
        break;
      } catch { await pause(100); }
    }
    assert(port, 'Chrome did not open a debugging port');
    const pages = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
    ws = new WebSocket(pages.find((page) => page.type === 'page').webSocketDebuggerUrl);
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(Error('Chrome websocket timeout')), 10000);
      ws.onopen = () => { clearTimeout(timer); resolve(); };
      ws.onerror = (error) => { clearTimeout(timer); reject(error); };
    });
    let sequence = 0;
    const pending = new Map(), errors = [];
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data);
      if (message.id) {
        const request = pending.get(message.id);
        if (request) {
          pending.delete(message.id);
          clearTimeout(request.timer);
          if (message.error) request.reject(Error(JSON.stringify(message.error)));
          else request.resolve(message.result);
        }
      } else if (message.method === 'Runtime.exceptionThrown') {
        errors.push(message.params.exceptionDetails.exception?.description || message.params.exceptionDetails.text);
      }
    };
    const send = (method, params = {}) => new Promise((resolve, reject) => {
      const id = ++sequence;
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(Error(`Chrome command timed out: ${method}`));
      }, 15000);
      pending.set(id, { resolve, reject, timer });
      ws.send(JSON.stringify({ id, method, params }));
    });
    const evaluate = async (expression) => {
      const result = await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
      if (result.exceptionDetails) throw Error(JSON.stringify(result.exceptionDetails));
      return result.result?.value;
    };
    const captureGuide = async (name) => {
      if (!process.env.OFFICE_TEST_SCREENSHOT_DIR) return;
      const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
      fs.mkdirSync(process.env.OFFICE_TEST_SCREENSHOT_DIR, { recursive: true });
      fs.writeFileSync(path.join(process.env.OFFICE_TEST_SCREENSHOT_DIR, `${name}.png`), Buffer.from(shot.data, 'base64'));
    };
    const waitFor = async (expression) => {
      for (let attempt = 0; attempt < 60; attempt++) {
        assert.deepEqual(errors, [], 'Browser raised a JavaScript exception');
        if (await evaluate(expression)) return;
        await pause(500);
      }
      throw Error(`Timed out waiting for ${expression}`);
    };
    await send('Runtime.enable');
    await send('Page.enable');
    await send('Network.enable');
    await send('Network.setCookies', { cookies: [JSON.parse(process.env.OFFICE_TEST_COOKIE)] });
    await send('Page.navigate', { url: process.argv[2] });
    await waitFor(`!!document.querySelector('#neo-office canvas') && !document.querySelector('.office-loading')`);
    await captureGuide('van-phong-3d');
    await evaluate(`document.querySelector('[data-office-tab="schedule"]').click()`);
    await waitFor(`!document.querySelector('[data-office-panel="schedule"]').hidden`);
    await captureGuide('lich-cong-viec');
    await evaluate(`document.querySelector('[data-office-tab="schedule"]').click()`);
    await waitFor(`document.querySelector('[data-film-state]').dataset.filmState === 'unverified'`);
    // A background status read may be in flight when the initial label is rendered.
    for (let attempt = 0; attempt < 3; attempt++) {
      if (await evaluate(`document.querySelector('[data-film-state]').dataset.filmState === 'healthy'`)) break;
      await evaluate(`document.querySelector('[data-film-check]').requestSubmit()`);
      await pause(1000);
    }
    await waitFor(`document.querySelector('[data-film-state]').dataset.filmState === 'healthy'`);
    await evaluate(`document.querySelector('[data-office-tab="mail"]').click()`);
    await waitFor(`document.querySelectorAll('.mailbox-item').length > 0`);
    await evaluate(`Array.from(document.querySelectorAll('.mailbox-item')).find(x => x.textContent.includes('Báo cáo kiểm thử')).click()`);
    await waitFor(`document.querySelectorAll('.mail-report-metric').length === 4 && document.querySelectorAll('.mail-chart-row').length === 1`);
    await evaluate(`Array.from(document.querySelectorAll('.mailbox-item')).find(x => x.textContent.includes('Bản phim đã hoàn thành')).click()`);
    await waitFor(`!!document.querySelector('#office-mail-detail a.mail-task-link')`);
    await evaluate(`document.querySelector('#office-mail-detail a.mail-task-link').click()`);
    await waitFor(`document.querySelector('#office-agent-dialog').open && document.querySelector('#agent-work-list').textContent.includes('Kịch bản hoàn chỉnh')`);
    await waitFor(`document.querySelectorAll('#agent-work-list [role=tab]').length >= 3`);
    await evaluate(`[...document.querySelectorAll('#agent-work-list [role=tab]')].find(t=>t.dataset.projectKey===${JSON.stringify(process.env.OFFICE_TEST_SECOND_PROJECT)}).click()`);
    assert(await evaluate(`[...document.querySelectorAll('#agent-work-list [role=tabpanel]')].filter(p=>!p.hidden).every(p=>p.textContent.includes('Phim thứ hai')&&!p.textContent.includes('Phim realtime'))`),'Tab nhân viên trộn dự án');
    await waitFor(`!!document.querySelector('#agent-personality-form [name="name"]').value`);
    await evaluate(`document.querySelector('.agent-memory').open = true; const profileForm = document.querySelector('#agent-personality-form'); profileForm.elements.name.value = 'Châu'; profileForm.requestSubmit()`);
    await waitFor(`document.querySelector('#agent-dialog-title').textContent === 'Châu'`);
    await evaluate(`document.querySelector('#agent-randomize-profile').click()`);
    await waitFor(`document.querySelector('#agent-memory-status').textContent.includes('Đã tạo và lưu tính cách mới')`);
    assert(await evaluate(`document.querySelector('#agent-personality-form [name="name"]').value === 'Châu'`), 'Randomizing personality changed the employee name');
    await waitFor(`!document.querySelector('#agent-chat-form button').disabled`);
    await evaluate(`const chatForm = document.querySelector('#agent-chat-form'); chatForm.elements.message.value = 'Chào bạn, nhớ lời chào của mình nhé'; chatForm.requestSubmit()`);
    await waitFor(`!!document.querySelector('.agent-chat-line.typing') && document.querySelector('#agent-chat-form button').disabled`);
    await evaluate(`document.querySelector('#agent-chat-refresh').click()`);
    await waitFor(`document.querySelector('#agent-chat-log').textContent.includes('Mình đã nhớ lời chào của bạn.') && !document.querySelector('#agent-chat-form button').disabled`);
    await evaluate(`document.querySelector('#agent-chat-refresh').click()`);
    await waitFor(`document.querySelectorAll('#agent-chat-log .agent-chat-line.own').length === 1 && !document.querySelector('#agent-chat-form button').disabled`);
    await evaluate(`document.querySelector('#agent-dialog-close').click(); document.querySelector('[data-office-tab="mail"]').click()`);
    await waitFor(`!!document.querySelector('.mail-reply-form textarea')`);
    await evaluate(`const form = document.querySelector('.mail-reply-form'); form.querySelector('textarea').value = 'Sửa đoạn kết thành có hậu'; form.requestSubmit()`);
    await waitFor(`document.querySelector('#office-mail-detail').textContent.includes('Sửa đoạn kết thành có hậu')`);
    // Review a department job and an office task without leaving the 3D document.
    await evaluate(`window.officeDocumentMarker = 'office-popup'; document.querySelector('[data-open-work-results="all"]').click()`);
    await waitFor(`document.querySelector('#office-results-dialog').open && !!document.querySelector('[data-office-job-detail]')`);
    await evaluate(`{const d=document.querySelector('[data-results-department]');d.value='';d.dispatchEvent(new Event('change'));}`);
    assert(await evaluate(`[...document.querySelectorAll('[data-results-projects] [role=tab]')].some(t=>t.dataset.projectKey===${JSON.stringify(process.env.OFFICE_TEST_FIRST_PROJECT)})`));
    assert(await evaluate(`[...document.querySelectorAll('[data-results-projects] [role=tab]')].some(t=>t.dataset.projectKey===${JSON.stringify(process.env.OFFICE_TEST_SECOND_PROJECT)})`));
    await evaluate(`[...document.querySelectorAll('[data-results-projects] [role=tab]')].find(t=>t.dataset.projectKey===${JSON.stringify(process.env.OFFICE_TEST_SECOND_PROJECT)}).click()`);
    await waitFor(`document.querySelector('[data-results-projects] [aria-selected=true]')?.dataset.projectKey===${JSON.stringify(process.env.OFFICE_TEST_SECOND_PROJECT)}`);
    assert(await evaluate(`[...document.querySelectorAll('[data-results-jobs] option')].every(o=>o.textContent.includes('Phim thứ hai'))`), 'Công việc bị trộn giữa các dự án');
    await captureGuide('cong-viec-ket-qua');
    const selectResult = async (kind, id) => {
      await evaluate(`{const d=document.querySelector('[data-results-department]');d.value='';d.dispatchEvent(new Event('change'));}`);
      const projectKey = kind === 'task' ? '__unassigned__' : process.env.OFFICE_TEST_FIRST_PROJECT;
      await evaluate(`{const t=[...document.querySelectorAll('[data-results-projects] [role=tab]')].find(t=>t.dataset.projectKey===${JSON.stringify(projectKey)});if(t)t.click();}`);
      await evaluate(`{const jobs=document.querySelector('[data-results-jobs]');jobs.value=${JSON.stringify(`${kind}:${id}`)};jobs.dispatchEvent(new Event('change'));}`);
      await waitFor(`document.querySelector('[data-office-job-detail]')?.dataset.officeJobDetail === ${JSON.stringify(id)}`);
    };
    await selectResult('workflow',process.env.OFFICE_TEST_CATALOG_JOB);
    await evaluate(`{const f=document.querySelector('form[action$="/studio/future-review"]');f.elements.mode.value='auto';f.requestSubmit();}`);
    await waitFor(`document.querySelector('form[action$="/studio/future-review"] select').value==='auto' && !document.querySelector('form[action$="/studio/future-review"] button').disabled && document.querySelector('[data-results-content]').textContent.includes('Chờ duyệt')`);
    await evaluate(`{const f=document.querySelector('form[action$="/catalog/decision"]');f.elements.feedback.value='Giữ góp ý danh mục';f.elements.feedback.dispatchEvent(new Event('input',{bubbles:true}));document.dispatchEvent(new Event('workspace:change'));}`);
    await waitFor(`document.querySelector('[data-results-status]').textContent.includes('Góp ý đang nhập được giữ nguyên')`);
    assert.equal(await evaluate(`document.querySelector('form[action$="/catalog/decision"]').elements.feedback.value`),'Giữ góp ý danh mục');
    await evaluate(`document.querySelector('form[action$="/catalog/decision"] button[value="approve"]').click()`);
    await waitFor(`document.querySelector('[data-results-content]').textContent.includes('Đang xác nhận duyệt')`);
    await selectResult('task',process.env.OFFICE_TEST_REVIEW_TASK);
    await evaluate(`document.querySelector('[data-results-content] button[formaction$="/complete"]').click()`);
    await waitFor(`document.querySelector('[data-results-content] header p').textContent.includes('done')`);
    assert.equal(await evaluate(`location.pathname`),new URL(process.argv[2]).pathname);
    assert.equal(await evaluate(`window.officeDocumentMarker`),'office-popup');
    await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
    await pause(300);
    assert(await evaluate(`document.querySelector('#office-results-dialog').getBoundingClientRect().right <= innerWidth`),'Results dialog exceeds mobile viewport');
    assert(await evaluate(`document.querySelector('[data-results-content]').scrollWidth <= document.querySelector('[data-results-content]').clientWidth+1`),'Results content overflows horizontally');
    await evaluate(`document.querySelector('[data-results-close]').click()`);
    await send('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 1, mobile: false });
    await pause(500);
    assert(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth + 1`), 'Mobile overflow');
    assert(await evaluate(`document.querySelector('#office-dock').getBoundingClientRect().top >= document.querySelector('.office-hud').getBoundingClientRect().bottom`), 'Dock covers the toolbar');
    assert.deepEqual(errors, []);
    if (process.env.OFFICE_TEST_SCREENSHOT) {
      const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
      fs.writeFileSync(process.env.OFFICE_TEST_SCREENSHOT, Buffer.from(shot.data, 'base64'));
    }
    await evaluate(`setTimeout(() => document.querySelector('.work-log-link').click(), 50)`);
    await waitFor(`!!document.querySelector('.work-log-filters') && document.querySelectorAll('.work-log-event').length > 0`);
    await evaluate(`{const filters = document.querySelector('.work-log-filters'); filters.elements.status.value = 'done'; filters.elements.source.value = 'task'; setTimeout(() => filters.requestSubmit(),50);}`);
    await waitFor(`location.search.includes('status=done') && document.querySelectorAll('.work-log-event').length === 2`);
    assert(await evaluate(`document.querySelector('.work-log-list, main').textContent.includes('Bản phim đã hoàn thành')`));
    assert(await evaluate(`document.documentElement.scrollWidth <= window.innerWidth + 1`), 'Work logs mobile overflow');
    if (process.env.OFFICE_TEST_SCREENSHOT) {
      const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
      fs.writeFileSync(process.env.OFFICE_TEST_SCREENSHOT.replace('.png', '-logs.png'), Buffer.from(shot.data, 'base64'));
    }
    await evaluate(`setTimeout(() => Array.from(document.querySelectorAll('.work-log-content > a')).find(a=>a.parentElement.textContent.includes('Bản phim đã hoàn thành')).click(),50)`);
    await waitFor(`location.pathname.includes('/tasks/') && document.body.textContent.includes('Kịch bản hoàn chỉnh')`);
    await send('Page.navigate', { url: process.env.OFFICE_TEST_LIVE_JOB });
    await waitFor(`!!document.querySelector('[data-live-region]') && document.querySelector('[data-live-state]').textContent.includes('Cập nhật trực tiếp')`);
    await waitFor(`document.querySelector('[data-live-region]').textContent.includes('Kết nối lại Film Studio')`);
    await captureGuide('chi-tiet-cong-viec');
    await evaluate(`window.liveDocumentMarker = 'same-document'`);
    fs.writeFileSync(process.env.OFFICE_TEST_CONTROL, 'review');
    await waitFor(`document.querySelector('[data-live-region]').textContent.includes('Kịch bản cập nhật realtime') && !!document.querySelector('form[action$="/reject"]')`);
    assert.equal(await evaluate(`window.liveDocumentMarker`), 'same-document', 'Live updates reloaded the document');
    await evaluate(`{ const feedback = document.querySelector('form[action$="/reject"] textarea'); feedback.focus(); feedback.value = 'Giữ góp ý đang nhập'; feedback.dispatchEvent(new Event('input', {bubbles:true})); }`);
    fs.writeFileSync(process.env.OFFICE_TEST_CONTROL, 'done');
    await waitFor(`document.body.textContent.includes('Có trạng thái mới.')`);
    assert.equal(await evaluate(`document.querySelector('form[action$="/reject"] textarea').value`), 'Giữ góp ý đang nhập');
    await evaluate(`{ const feedback = document.querySelector('form[action$="/reject"] textarea'); feedback.form.reset(); feedback.blur(); }`);
    await waitFor(`document.querySelector('[data-live-region]').textContent.includes('Đã hoàn tất realtime')`);
    await send('Page.navigate', { url: process.argv[2] + '/studio' });
    await waitFor(`!!document.querySelector('.studio-flow') && document.querySelector('[data-live-state]').textContent.includes('Cập nhật trực tiếp')`);
    await captureGuide('ke-hoach-phim');
    fs.writeFileSync(process.env.OFFICE_TEST_CONTROL, 'plan');
    await waitFor(`document.querySelector('[data-live-region]').textContent.includes('Tên phim cập nhật realtime')`);
    await waitFor(`document.querySelector('.budget-suggestion').textContent.includes('Gợi ý:')`);
    fs.writeFileSync(process.env.OFFICE_TEST_CONTROL, 'auth');
    await waitFor(`document.querySelector('[data-film-state]').dataset.filmState === 'auth_error' && !document.querySelector('[data-film-reconnect]').hidden`);
    await require('./skills_smoke.cjs')({ send, evaluate, waitFor, base: process.argv[2] });
    await send('Page.navigate', { url: process.argv[2] + '/skills' });
    await waitFor(`!!document.querySelector('[data-live-region]') && document.body.textContent.includes('Skill phòng ban')`);
    await captureGuide('skill-phong-ban');
    assert.deepEqual(errors, []);
    console.log('Browser: live job/plan/header updates and unsaved form protection OK');
  } catch (error) {
    console.error(error.stack || error);
    process.exitCode = 1;
  } finally {
    if (ws) ws.close();
    if (chrome.exitCode === null && !launchError) {
      const closed = once(chrome, 'close');
      chrome.kill('SIGTERM');
      await closed;
    }
    await fs.promises.rm(profile, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
  }
})();
