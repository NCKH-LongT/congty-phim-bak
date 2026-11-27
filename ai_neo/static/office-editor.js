const host = document.getElementById('office-editor');
if (host) {
  const data = JSON.parse(document.getElementById('office-editor-data').textContent);
  const canvas = document.getElementById('office-editor-canvas');
  const ctx = canvas.getContext('2d');
  const status = document.getElementById('office-editor-status');
  const names = new Map(data.departments.map((item) => [item.id, item.name]));
  let plan = structuredClone(data.draft);
  let revision = data.revision;
  let publishedRevision = data.published_revision;
  let selected = null;
  let dragging = false;
  let dragOffset = {x:0,z:0};
  let dirty = false;
  const undo = [];
  const redo = [];
  const px = (x) => 460 + x * 20;
  const py = (z) => 240 + z * 20;
  const toWorld = (event) => {
    const box = canvas.getBoundingClientRect();
    return {x: (event.clientX - box.left) * canvas.width / box.width / 20 - 23,
      z: (event.clientY - box.top) * canvas.height / box.height / 20 - 12};
  };
  const snap = (number) => Math.round(number * 2) / 2;
  const remember = () => { undo.push(structuredClone(plan)); if (undo.length > 60) undo.shift(); redo.length = 0; };
  const label = (item) => item.type === 'room' ? names.get(item.department_id) || 'Phòng mới' :
    ({desk:'Bàn', chair:'Ghế', wall:'Tường', screen:'Màn hình', reel:'Cuộn phim', sign:'Biển'})[item.type];
  const colors = {room:'#5bcbb6', desk:'#c6a783', chair:'#a5a0f5', wall:'#667b91',
    screen:'#75cde5', reel:'#f0be79', sign:'#ef9db7'};
  function draw() {
    ctx.fillStyle = '#142237'; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = '#253b51'; ctx.lineWidth = 1;
    for (let x = -22; x <= 22; x += 1) { ctx.beginPath(); ctx.moveTo(px(x), 0); ctx.lineTo(px(x), canvas.height); ctx.stroke(); }
    for (let z = -12; z <= 20; z += 1) { ctx.beginPath(); ctx.moveTo(0, py(z)); ctx.lineTo(canvas.width, py(z)); ctx.stroke(); }
    ctx.fillStyle = '#2e4657'; ctx.fillRect(25, py(11), canvas.width - 50, py(13) - py(11));
    ctx.fillStyle = '#a9c2d5'; ctx.font = '14px system-ui'; ctx.fillText('LỐI ĐI → KHU SINH HOẠT', 30, py(12.2));
    for (const item of plan.objects) {
      ctx.save(); ctx.translate(px(item.x), py(item.z)); ctx.rotate(item.rotation * Math.PI / 180);
      ctx.fillStyle = colors[item.type];
      ctx.fillRect(-item.width * 10, -item.depth * 10, item.width * 20, item.depth * 20);
      ctx.strokeStyle = item.id === selected ? '#fff9b0' : '#102033'; ctx.lineWidth = item.id === selected ? 4 : 2;
      ctx.strokeRect(-item.width * 10, -item.depth * 10, item.width * 20, item.depth * 20);
      ctx.fillStyle = '#102033'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.font = item.type === 'room' ? 'bold 13px system-ui' : '12px system-ui';
      const text = label(item) || item.type;
      ctx.fillText(text.length > 22 ? text.slice(0, 20) + '…' : text, 0, 0, Math.max(25, item.width * 18));
      ctx.restore();
    }
  }
  function hit(x, z) {
    for (const item of [...plan.objects].reverse()) {
      const angle = -item.rotation * Math.PI / 180;
      const dx = x - item.x; const dz = z - item.z;
      const localX = dx * Math.cos(angle) - dz * Math.sin(angle);
      const localZ = dx * Math.sin(angle) + dz * Math.cos(angle);
      if (Math.abs(localX) <= item.width / 2 && Math.abs(localZ) <= item.depth / 2) return item;
    }
    return null;
  }
  canvas.addEventListener('pointerdown', (event) => {
    const point = toWorld(event); const item = hit(point.x, point.z);
    selected = item?.id || null; dragging = Boolean(item); dirty = false;
    if (dragging) { dragOffset = {x:item.x - point.x, z:item.z - point.z}; remember(); canvas.setPointerCapture(event.pointerId); }
    draw();
  });
  canvas.addEventListener('pointermove', (event) => {
    if (!dragging || !selected) return;
    const item = plan.objects.find((candidate) => candidate.id === selected);
    if (!item) return;
    const point = toWorld(event);
    const previous = {x:item.x,z:item.z};
    item.x = snap(Math.max(item.type === 'room' ? -15.5 : -18,
      Math.min(item.type === 'room' ? 15.5 : 18, point.x + dragOffset.x)));
    item.z = snap(Math.max(-10, Math.min(item.type === 'room' ? 8 : 20, point.z + dragOffset.z)));
    if (item.type === 'room') {
      for (const child of plan.objects.filter((candidate) => candidate.type !== 'room' && candidate.department_id === item.department_id)) {
        child.x = snap(Math.max(-18, Math.min(18, child.x + item.x - previous.x)));
        child.z = snap(Math.max(-10, Math.min(20, child.z + item.z - previous.z)));
      }
    }
    dirty = true; draw();
  });
  canvas.addEventListener('pointerup', () => { dragging = false; if (dirty) status.textContent = 'Có thay đổi chưa lưu'; });
  canvas.addEventListener('pointercancel', () => { dragging = false; });
  function add(kind) {
    remember();
    const size = {desk:[1.7,.9], chair:[.7,.7], wall:[3,.3], screen:[1.3,.3], reel:[1.2,1.2], sign:[2,.4]}[kind];
    const anchor = plan.objects.find((candidate) => candidate.id === selected);
    const room = anchor?.type === 'room' ? anchor : plan.objects.find((candidate) => candidate.type === 'room' && candidate.department_id === anchor?.department_id);
    const item = {id:crypto.randomUUID(), type:kind, department_id:room?.department_id || '', x:room?.x || 0, z:room?.z || 0,
      rotation:0, width:size[0], depth:size[1]};
    plan.objects.push(item); selected = item.id; dirty = true; status.textContent = 'Có thay đổi chưa lưu'; draw();
  }
  async function post(action, fields) {
    const body = new URLSearchParams({csrf:host.dataset.csrf, revision:String(revision), ...fields});
    const response = await fetch(`${location.pathname}/${action}`, {method:'POST', credentials:'same-origin',
      headers:{'Content-Type':'application/x-www-form-urlencoded'}, body});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
    return result;
  }
  host.querySelectorAll('[data-editor-add]').forEach((button) => button.addEventListener('click', () => add(button.dataset.editorAdd)));
  host.querySelectorAll('[data-editor-action]').forEach((button) => button.addEventListener('click', async () => {
    const action = button.dataset.editorAction;
    const item = plan.objects.find((candidate) => candidate.id === selected);
    if (action === 'rotate' && item && item.type !== 'room') {
      remember(); item.rotation = (item.rotation + 90) % 360; dirty = true; draw();
    } else if (action === 'delete' && item && item.type !== 'room') {
      remember(); plan.objects = plan.objects.filter((candidate) => candidate.id !== selected); selected = null; dirty = true; draw();
    } else if (action === 'undo' && undo.length) {
      redo.push(structuredClone(plan)); plan = undo.pop(); dirty = true; draw();
    } else if (action === 'redo' && redo.length) {
      undo.push(structuredClone(plan)); plan = redo.pop(); dirty = true; draw();
    } else if (action === 'save' || action === 'publish') {
      button.disabled = true;
      try {
        if (action === 'save' || dirty || revision === 0) {
          const saved = await post('save', {layout:JSON.stringify(plan)});
          revision = saved.revision; dirty = false;
        }
        if (action === 'publish') {
          await post('publish', {}); publishedRevision = revision;
          status.textContent = `Đã xuất bản revision ${publishedRevision}. Mở văn phòng 3D để xem.`;
        } else status.textContent = `Đã lưu bản nháp revision ${revision}`;
      } catch (error) { status.textContent = error.message; }
      finally { button.disabled = false; }
    }
  }));
  draw();
}
