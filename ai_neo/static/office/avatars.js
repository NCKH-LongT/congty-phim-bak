import { sendAgentForm } from './api.js';
// Upload and assign character assets in the employee dialog.

export function createAvatarPanel(office) {
  const { mount } = office;
  const animationForm = document.getElementById('agent-animation-form');
  const animationFields = document.getElementById('agent-animation-fields');
  const animationLabels = { idle: 'Đứng nghỉ', walk: 'Đi bộ', talk: 'Trò chuyện', work: 'Đang làm việc',
    eat: 'Ăn uống', play: 'Giải trí', happy: 'Vui', sad: 'Buồn', ride: 'Ngồi xe' };
  function renderAnimations() {
    const asset = office.staff.characterAssets.find(item => item.id === document.getElementById('agent-asset-select').value);
    animationForm.hidden = !asset;
    animationFields.replaceChildren();
    if (!asset) return;
    document.getElementById('agent-animation-clips').textContent = asset.animations.length
      ? `Đọc được ${asset.animations.length} clip: ${asset.animations.join(', ')}`
      : 'GLB này không có clip animation; nhân vật vẫn dùng chuyển động mặc định.';
    for (const [state, title] of Object.entries(animationLabels)) {
      const label = document.createElement('label'); label.textContent = title;
      const select = document.createElement('select'); select.name = state;
      select.add(new Option('Tự chọn theo tên / dùng tư thế mặc định', ''));
      for (const clip of asset.animations) select.add(new Option(clip, clip));
      select.value = asset.animation_map[state] || '';
      label.append(select); animationFields.append(label);
    }
  }
  function renderAssetOptions(character, selected = character.data.character_asset_id || '') {
    const select = document.getElementById('agent-asset-select');
    select.replaceChildren(new Option('Mẫu mặc định', ''));
    for (const asset of office.staff.characterAssets) select.add(new Option(`${asset.name} · ${(asset.size / 1048576).toFixed(1)} MB`, asset.id));
    select.value = selected;
    renderAnimations();
    office.ui.assetStatus.textContent = character.assetError || '';
  }
  document.getElementById('agent-asset-select').addEventListener('change', renderAnimations);
  animationForm.addEventListener('submit', async event => {
    event.preventDefault();
    const id = document.getElementById('agent-asset-select').value;
    if (!id) return;
    const button = animationForm.querySelector('button'); button.disabled = true;
    office.ui.assetStatus.textContent = 'Đang lưu animation…';
    try {
      const body = new URLSearchParams(new FormData(animationForm)); body.set('csrf', mount.dataset.csrf);
      const response = await fetch(`/companies/${mount.dataset.company}/character-assets/${id}/animations`, {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body,
      });
      const asset = await response.json();
      if (!response.ok) throw new Error(asset.error || `HTTP ${response.status}`);
      office.staff.characterAssets = office.staff.characterAssets.map(item => item.id === id ? asset : item);
      for (const character of office.staff.characters) if (character.data.character_asset_id === id && character.customModel)
        character.customModel.mapping = asset.animation_map;
      office.ui.assetStatus.textContent = 'Đã gán clip cho các hoạt động của mẫu 3D.';
    } catch (error) { office.ui.assetStatus.textContent = error.message; }
    finally { button.disabled = false; }
  });
  office.ui.assetUpload.addEventListener('submit', async (event) => {
    event.preventDefault();
    const file = office.ui.assetUpload.elements.asset.files[0];
    const character = office.ui.activeCharacter;
    if (!file || !character) return;
    if (!file.name.toLowerCase().endsWith('.glb') || file.size > 25 * 1024 * 1024) {
      office.ui.assetStatus.textContent = 'Chọn file .glb tối đa 25 MB.'; return;
    }
    const button = office.ui.assetUpload.querySelector('button'); button.disabled = true;
    office.ui.assetStatus.textContent = 'Đang tải mẫu 3D…';
    try {
      const response = await fetch(`/companies/${mount.dataset.company}/character-assets`, {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'model/gltf-binary',
          'X-CSRF-Token': mount.dataset.csrf, 'X-Asset-Name': encodeURIComponent(file.name) }, body: file,
      });
      let asset;
      try { asset = await response.json(); } catch (_) { throw new Error(`Không tải được file (HTTP ${response.status}).`); }
      if (!response.ok) throw new Error(asset.error || `HTTP ${response.status}`);
      office.staff.characterAssets = [asset, ...office.staff.characterAssets.filter((item) => item.id !== asset.id)];
      if (office.ui.activeCharacter === character) {
        renderAssetOptions(character, asset.id);
        office.ui.assetStatus.textContent = 'Đã tải lên. Chọn phạm vi rồi bấm Áp dụng mẫu.';
        office.ui.assetUpload.reset();
      }
    } catch (error) { office.ui.assetStatus.textContent = error.message; }
    finally { button.disabled = false; }
  });
  office.ui.assetForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const character = office.ui.activeCharacter;
    if (!character) return;
    const button = office.ui.assetForm.querySelector('button'); button.disabled = true;
    try {
      await sendAgentForm(office.mount, office.ui.assetForm, `/companies/${mount.dataset.company}/agents/${character.id}/character-asset`);
      office.ui.assetStatus.textContent = 'Đã lưu lựa chọn mẫu nhân vật.';
      await office.live.refreshAgents();
    } catch (error) { office.ui.assetStatus.textContent = error.message; }
    finally { button.disabled = false; }
  });
  return { renderAssetOptions };
}
