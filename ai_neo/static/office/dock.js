// Office tabs, dock panels and fullscreen controls.


export function createDock(office) {
  const { mount } = office;
  const dock = mount.querySelector('#office-dock');
  const dockTitle = mount.querySelector('#office-dock-title');
  const dockTabs = [...mount.querySelectorAll('[data-office-tab]')];
  function closeDock() {
    dock.hidden = true;
    dock.classList.remove('mail-open', 'society-open');
    dockTabs.forEach((button) => { button.classList.remove('active'); button.setAttribute('aria-expanded', 'false'); });
    if (!office.ui.dialog.open) office.camera.selection.hidden = !office.camera.selection.dataset.agentId;
  }
  function openTab(tab) {
    const button = dockTabs.find((item) => item.dataset.officeTab === tab);
    if (!button) return;
    if (!dock.hidden && button.classList.contains('active')) { closeDock(); return; }
    if (office.ui.dialog.open) office.ui.dialog.close();
    office.camera.selection.hidden = true;
    dock.hidden = false;
    dock.classList.toggle('mail-open', tab === 'mail');
    dock.classList.toggle('society-open', ['market', 'schedule'].includes(tab));
    dockTitle.textContent = button.textContent.trim();
    dockTabs.forEach((item) => {
      const active = item === button;
      item.classList.toggle('active', active);
      item.setAttribute('aria-expanded', String(active));
    });
    mount.querySelectorAll('[data-office-panel]').forEach((panel) => { panel.hidden = panel.dataset.officePanel !== tab; });
    if (tab === 'mail') office.mail.refreshMailbox();
    if (['market','schedule'].includes(tab)) mount.dispatchEvent(new Event('society-open'));
  }
  dockTabs.forEach((button) => button.addEventListener('click', () => openTab(button.dataset.officeTab)));
  setInterval(() => { if (!dock.hidden && dock.classList.contains('mail-open')) office.mail.refreshMailbox(); }, 10000);
  mount.querySelector('#office-dock-close').addEventListener('click', closeDock);
  const fullscreenButton = mount.querySelector('#office-fullscreen');
  function updateFullscreenButton() {
    const active = document.fullscreenElement === mount;
    mount.querySelector('#office-fullscreen-status').textContent = '';
    fullscreenButton.textContent = active ? '⛶ Thoát toàn màn hình' : '⛶ Toàn màn hình';
    fullscreenButton.setAttribute('aria-label', active ? 'Thoát toàn màn hình văn phòng 3D' : 'Mở toàn màn hình văn phòng 3D');
    fullscreenButton.setAttribute('aria-pressed', String(active));
    requestAnimationFrame(office.camera.resize);
  }
  fullscreenButton.addEventListener('click', async () => {
    try {
      if (document.fullscreenElement === mount) await document.exitFullscreen();
      else await mount.requestFullscreen();
    } catch (error) {
      mount.querySelector('#office-fullscreen-status').textContent = `Không mở được toàn màn hình: ${error.message}`;
    }
  });
  document.addEventListener('fullscreenchange', updateFullscreenButton);
  mount.addEventListener('keydown', (event) => { if (event.key === 'Escape' && !dock.hidden && !office.results?.isOpen()) closeDock(); });
  office.mail.refreshMailbox();
  setInterval(office.mail.refreshMailbox, 30000);
  return { dock, closeDock, openTab };
}
