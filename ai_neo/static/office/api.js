// Shared employee form submission with CSRF and JSON error handling.
export async function sendAgentForm(mount, form, url) {
  const body = new URLSearchParams(new FormData(form));
  body.set('csrf', mount.dataset.csrf);
  const response = await fetch(url, { method: 'POST', credentials: 'same-origin',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' }, body });
  let result;
  try { result = await response.json(); } catch (_) { throw new Error(`HTTP ${response.status}`); }
  if (!response.ok) throw new Error(result.error || `HTTP ${response.status}`);
  return result;
}
