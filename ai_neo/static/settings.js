const picker = document.querySelector('.film-project-picker');
const modelForm = document.querySelector('#model-form');
document.querySelectorAll('.model-preset').forEach((preset) => {
  preset.addEventListener('click', () => {
    if (!modelForm) return;
    modelForm.open = true;
    const form = modelForm.querySelector('form');
    for (const [field, value] of Object.entries({
      name: preset.dataset.name,
      base_url: preset.dataset.baseUrl,
      model_name: preset.dataset.modelName,
      modality: preset.dataset.modality,
      secret_env: preset.dataset.secretEnv,
      input_cost: preset.dataset.inputCost,
      output_cost: preset.dataset.outputCost,
    })) form.elements.namedItem(field).value = value;
    form.elements.namedItem('reference_pricing').checked = preset.dataset.referencePrice === '1';
    form.elements.namedItem('api_key').value = '';
    modelForm.scrollIntoView({ behavior: 'smooth', block: 'center' });
    if (preset.dataset.secretEnv) form.elements.namedItem('api_key').focus({ preventScroll: true });
  });
});
modelForm?.querySelectorAll('[name="input_cost"], [name="output_cost"]').forEach((input) => {
  input.addEventListener('input', () => {
    modelForm.querySelector('[name="reference_pricing"]').checked = false;
  });
});
if (picker) {
  const select = picker.querySelector('select');
  const status = picker.querySelector('[role="status"]');
  fetch(picker.dataset.projectsUrl, { credentials: 'same-origin' })
    .then(async (response) => {
      if (!response.ok) throw new Error(`Không tải được dự án (HTTP ${response.status}).`);
      return response.json();
    })
    .then((projects) => {
      select.replaceChildren();
      const placeholder = document.createElement('option');
      placeholder.value = '';
      placeholder.textContent = 'Chọn dự án';
      select.append(placeholder);
      for (const project of projects) {
        const option = document.createElement('option');
        option.value = project.id;
        option.textContent = project.name;
        option.selected = project.id === picker.dataset.currentProject;
        select.append(option);
      }
      if (!projects.length) status.textContent = 'Tài khoản Film Studio chưa có dự án.';
    })
    .catch((error) => { status.textContent = error.message; });
}

const snapshot = document.querySelector('.film-snapshot');
if (snapshot) {
  const button = snapshot.querySelector('button');
  const output = snapshot.querySelector('pre');
  button.addEventListener('click', async () => {
    button.disabled = true;
    output.hidden = false;
    output.textContent = 'Đang tải tiến độ và asset…';
    try {
      const response = await fetch(snapshot.dataset.url, { credentials: 'same-origin' });
      if (!response.ok) throw new Error(`Không tải được dữ liệu Film Studio (HTTP ${response.status}).`);
      const data = await response.json();
      output.textContent = JSON.stringify(data, null, 2);
    } catch (error) {
      output.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}
