const reel = document.getElementById('film-reel');
if (reel) {
  document.querySelector('[data-reel-open]')?.addEventListener('click', () => reel.showModal());
  reel.querySelector('[data-reel-close]')?.addEventListener('click', () => reel.close());
  reel.querySelector('[data-reel-refresh]')?.addEventListener('click', () => location.reload());
  reel.addEventListener('click', (event) => { if (event.target === reel) reel.close(); });
}
