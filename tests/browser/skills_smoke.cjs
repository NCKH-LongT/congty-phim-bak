// Runs in the office browser fixture with a mocked director provider.
const assert = require('node:assert/strict');
const fs = require('node:fs');

module.exports = async ({ send, evaluate, waitFor, base }) => {
  await send('Page.navigate', { url: base + '/skills' });
  await waitFor(`document.readyState === 'complete' && document.querySelector('h1')?.textContent === 'Skill phòng ban' && !!document.querySelector('textarea[name="content"]')`);
  assert(await evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), 'Skills mobile overflow: ' +
    JSON.stringify(await evaluate(`[...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1).slice(0,8).map(e=>({tag:e.tagName,class:e.className,width:e.getBoundingClientRect().width,text:e.textContent.slice(0,80)}))`)));
  await evaluate(`{
    const field=document.querySelector('textarea[name="content"]');
    field.closest('details').open=true;
    field.value+='\\n- Checklist người dùng sửa từ trình duyệt.';
    field.form.requestSubmit();
  }`);
  await waitFor(`document.querySelector('textarea[name="content"]')?.form.elements.version.value === '2'`);
  await evaluate(`{
    const form=document.querySelector('form[action$="/improve"]');
    form.closest('details').open=true;
    form.elements.instruction.value='Cải tiến checklist chất lượng.';
    form.requestSubmit();
  }`);
  await waitFor(`document.body.textContent.includes('Đang chờ worker') && document.querySelector('[data-live-state]').textContent.includes('Cập nhật trực tiếp')`);
  await evaluate(`{
    window.skillsMarker='same-page';
    const field=document.querySelector('textarea[name="content"]');
    field.closest('details').open=true;field.focus();field.value+='\\nÝ đang soạn, chưa lưu';
    field.dispatchEvent(new Event('input',{bubbles:true}));
  }`);
  fs.writeFileSync(process.env.OFFICE_TEST_CONTROL, 'skill-improve');
  await waitFor(`document.body.textContent.includes('Có trạng thái mới.')`);
  assert(await evaluate(`document.querySelector('textarea[name="content"]').value.includes('Ý đang soạn, chưa lưu')`));
  await evaluate(`{const field=document.querySelector('textarea[name="content"]');field.form.reset();field.blur();}`);
  await waitFor(`!!document.querySelector('button[value="accept"]')`);
  assert.equal(await evaluate('window.skillsMarker'), 'same-page');
  assert(await evaluate(`document.body.textContent.includes('Bổ sung quy trình đối chiếu')`));
  await evaluate(`document.querySelector('button[value="accept"]').click()`);
  await waitFor(`document.readyState === 'complete' && document.querySelector('textarea[name="content"]')?.form.elements.version.value === '3'`);
  assert(await evaluate(`document.querySelector('textarea[name="content"]').value.includes('Bổ sung quy trình đối chiếu')`));
  assert(await evaluate(`document.documentElement.scrollWidth <= innerWidth + 1`), 'Skills diff mobile overflow');
  console.log('Browser: skill edit → director queue → realtime draft → owner approval; unsaved input preserved OK');
};
