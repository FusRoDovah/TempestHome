// Updating TempestHome itself (api.home_update*, system/relocate.py): the hint that a new version exists,
// the confirmation and the progress until TempestHome restarts. Shared by the sidebar, Settings and Applications.

import { call } from './api.js';
import { attempt, bytes, confirmDialog, h, icon, toast } from './dom.js';

/** What is known about TempestHome's newest version; null until asked. */
export const homeUpdate = { status: null, listeners: new Set() };

function changed() { homeUpdate.listeners.forEach((listener) => listener(homeUpdate.status)); }

/** Without fresh: once per start, as the setting allows. fresh: the user asked, so GitHub is always asked and
 *  problems are shown, unless quiet (when another check beside it already reports them). */
export async function checkHomeUpdate(fresh = false, quiet = !fresh) {
  const ask = () => call('home_update_status', fresh ? { fresh: true } : {});
  const status = quiet ? await ask().catch(() => null) : await attempt(ask);
  if (status) { homeUpdate.status = status; changed(); }
  return status;
}

/** The button that says a new version is there, or null. */
export function updateButton(attrs = {}) {
  const s = homeUpdate.status;
  if (!s?.update || !s.possible) return null;
  return h('button', { type: 'button', class: 'btn secondary small', onclick: updateHome, ...attrs }, icon('upgrade'), `Update to ${s.latest.version}`);
}

const LABEL = { waiting: 'Starting…', downloading: 'Downloading', checking: 'Checking the download…', installing: 'Unpacking…', done: 'Restarting TempestHome…' };

export async function updateHome() {
  const s = homeUpdate.status;
  if (!s?.update) return;
  if (!s.possible) { toast('When run from source, update the checkout instead.', true); return; }
  const r = s.latest;
  const ok = await confirmDialog({
    title: `Update TempestHome to ${r.version}?`,
    body: [
      h('dl', {},
        h('dt', {}, 'Now'), h('dd', {}, s.current),
        h('dt', {}, 'New'), h('dd', {}, `${r.version}${r.prerelease ? ' (pre-release)' : ''}`),
        h('dt', {}, 'Size'), h('dd', {}, bytes(r.size)),
        h('dt', {}, 'From'), h('dd', { class: 'mono' }, 'github.com/FusRoDovah/TempestHome')),
      h('p', { class: 'soft' }, 'The download is only used if it matches the checksum GitHub publishes. TempestHome then restarts in the same folder; ',
        'if anything goes wrong, the current version stays. Your data is kept, and a safety copy of it is made first.'),
      r.page && h('button', { type: 'button', class: 'btn ghost small', style: { alignSelf: 'flex-start' }, onclick: () => attempt(() => call('open_link', { url: r.page })) },
        icon('open_in_new'), 'What is new (GitHub)'),
    ],
    confirm: 'Update and restart',
  });
  if (!ok) return;
  const job = await attempt(() => call('home_update'));
  if (!job) return;
  const bar = h('span', { style: { width: '0%' } });
  const label = h('span', { class: 'mono soft' }, LABEL.waiting);
  const scrim = h('div', { class: 'scrim' }, h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'Updating TempestHome' },
    h('h2', {}, `Updating to ${r.version}`), h('div', { class: 'progress' }, bar), label));
  document.body.append(scrim);
  const timer = setInterval(async () => {
    const now = await call('home_update_job').catch(() => null);
    if (!now) return;
    if (now.state === 'failed') {
      clearInterval(timer);
      scrim.remove();
      toast(now.error, true);
      return;
    }
    const percent = now.state === 'downloading' && now.total ? Math.round((now.done / now.total) * 100) : 100;
    bar.style.width = `${percent}%`;
    label.textContent = now.state === 'downloading' ? `${LABEL.downloading} ${bytes(now.done)} of ${bytes(now.total)}` : LABEL[now.state] ?? '';
    if (now.state === 'done') clearInterval(timer);   // the window closes and the new version opens
  }, 400);
}
