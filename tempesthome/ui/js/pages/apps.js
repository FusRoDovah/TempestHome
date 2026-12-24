// Tempest apps: open, install and update from GitHub releases, locate, remove.

import { call } from '../api.js';
import { attempt, bytes, confirmDialog, fill, h, icon, toast } from '../dom.js';
import { shortcutList } from '../library.js';
import { checkHomeUpdate, homeUpdate, updateButton } from '../update.js';

/** Same order as installer.newer: is version a newer than b? */
function newer(a, b) {
  if (!a) return false;
  if (!b) return true;
  const key = (v) => String(v).split(/[.+-]/).slice(0, 4).map((p) => (/^\d+$/.test(p) ? Number(p) : 0));
  const [x, y] = [key(a), key(b)];
  for (let i = 0; i < Math.max(x.length, y.length); i += 1) {
    if ((x[i] ?? 0) !== (y[i] ?? 0)) return (x[i] ?? 0) > (y[i] ?? 0);
  }
  return false;
}

export async function apps(view) {
  let list = await call('apps');
  let checked = false;
  let poll = null;
  const releases = {};   // what Check GitHub found: kept while this page is open, whatever reloads the list
  if (!view.current()) return null;

  /** Takes a list from TempestHome and puts back what GitHub said, so Update buttons stay until updated. */
  function remember(next) {
    list = next.map((a) => {
      const release = a.release ?? releases[a.id];
      return release ? { ...a, release, update: Boolean(a.installed && a.version && newer(release.version, a.version)) } : a;
    });
  }

  function found(result) {
    for (const a of result) if (a.release) releases[a.id] = a.release;
    checked = true;
    remember(result);
  }

  const box = h('section', { class: 'card', 'aria-label': 'Tempest apps' });
  const note = h('p', { class: 'mono faint' });

  async function check() {
    const [result] = await Promise.all([attempt(() => call('apps_check')), checkHomeUpdate(true, true)]);
    if (result) { found(result); draw(); toast('Checked GitHub for new versions.'); }
  }

  function header() {
    view.header('Applications', 'Installed Tempest software · install and update from GitHub Releases',
      h('button', { class: 'btn', onclick: check }, icon('sync'), 'Check GitHub'));
  }

  async function install(a) {
    if (!a.release) {
      const result = await attempt(() => call('apps_check'));
      if (!result) return;
      found(result);
      a = list.find((x) => x.id === a.id);
      draw();
    }
    if (!a.release) { toast(`${a.name} has no Windows release on GitHub yet.`, true); return; }
    const r = a.release;
    const ok = await confirmDialog({
      title: `${a.installed ? 'Update' : 'Install'} ${a.name} ${r.version}?`,
      body: [
        h('dl', {},
          h('dt', {}, 'Version'), h('dd', {}, `${r.version}${r.prerelease ? ' (pre-release)' : ''}`),
          h('dt', {}, 'File'), h('dd', { class: 'mono' }, r.file),
          h('dt', {}, 'Size'), h('dd', {}, bytes(r.size)),
          h('dt', {}, 'From'), h('dd', { class: 'mono' }, `github.com/FusRoDovah/${a.name}`),
          h('dt', {}, 'Into'), h('dd', { class: 'mono' }, `${view.app.boot.folders.programs}\\${a.name}`)),
        h('p', { class: 'soft' }, 'The download is only installed if it matches the checksum GitHub publishes. Your data in the app is kept.'),
        a.installed && h('p', { class: 'warm' }, `Close ${a.name} before updating.`),
      ],
      confirm: a.installed ? 'Update' : 'Install',
    });
    if (!ok) return;
    const job = await attempt(() => call('app_install', { app: a.id }));
    if (job) { a.job = job; draw(); watch(); }
  }

  function watch() {
    if (poll) return;
    poll = setInterval(async () => {
      const jobs = await call('app_jobs').catch(() => []);
      let busy = false;
      for (const job of jobs) {
        const a = list.find((x) => x.id === job.app);
        const before = a?.job?.state;
        if (a) a.job = job;
        if (!['done', 'failed'].includes(job.state)) busy = true;
        if (before && before !== job.state && job.state === 'done') toast(`${a.name} ${job.version} is installed.`);
        if (before && before !== job.state && job.state === 'failed') toast(job.error, true);
      }
      if (!busy) {
        clearInterval(poll); poll = null;
        const fresh = await call('apps').catch(() => null);
        if (fresh) remember(fresh);
      }
      if (view.current()) draw();
    }, 400);
  }

  async function remove(a) {
    const ok = await confirmDialog({
      title: `Remove ${a.name}?`,
      body: h('p', { class: 'soft' }, `The program folder is deleted. ${a.name}'s own data (libraries, settings) is kept, so a new install continues where you left off.`),
      confirm: 'Remove', danger: true,
    });
    if (!ok) return;
    const result = await attempt(() => call('app_uninstall', { app: a.id }));
    if (result) { remember(result); draw(); toast(`${a.name} was removed.`); }
  }

  function jobView(job) {
    if (!job || job.state === 'done') return null;
    if (job.state === 'failed') return h('div', { class: 'job' }, h('p', { class: 'bad' }, job.error));
    const percent = job.total ? Math.round((job.done / job.total) * 100) : 0;
    const label = { waiting: 'Asking GitHub…', downloading: `Downloading ${bytes(job.done)} of ${bytes(job.total)}`,
      checking: 'Checking the download…', installing: 'Installing…' }[job.state];
    return h('div', { class: 'job' }, h('div', { class: 'progress' }, h('span', { style: { width: `${job.state === 'downloading' ? percent : 100}%` } })),
      h('span', { class: 'mono soft' }, label));
  }

  function row(a) {
    const busy = a.job && !['done', 'failed'].includes(a.job.state);
    const status = a.installed
      ? h('span', { class: 'chip good' }, icon('check_circle'), a.version ? `v${a.version}` : 'Installed')
      : h('span', { class: 'chip faint' }, 'Not installed');
    const latest = a.release
      ? h('span', { class: 'mono soft' }, `GitHub: ${a.release.version}${a.release.prerelease ? ' (pre-release)' : ''}`)
      : checked ? h('span', { class: 'mono faint' }, 'No Windows release yet') : null;
    const how = { installed: 'Installed by TempestHome', located: 'Chosen by you', detected: 'Found on this computer' }[a.how];
    const actions = [];
    if (a.installed) actions.push(h('button', { class: 'btn primary small', disabled: busy, onclick: () => attempt(async () => { await call('app_launch', { app: a.id }); toast(`${a.name} is starting.`); }) }, icon('open_in_new'), 'Open'));
    if (a.update) actions.push(h('button', { class: 'btn secondary small', disabled: busy, onclick: () => install(a) }, icon('upgrade'), 'Update'));
    if (!a.installed) actions.push(h('button', { class: 'btn primary small', disabled: busy || (checked && !a.release), onclick: () => install(a) }, icon('download'), 'Install'));
    if (!a.installed) actions.push(h('button', { class: 'btn small', disabled: busy, title: `Point TempestHome at an existing ${a.name}.exe`,
      onclick: async () => { const r = await attempt(() => call('app_locate', { app: a.id })); if (r) { remember(r); draw(); } } }, icon('folder_open'), 'Locate…'));
    if (a.managed) actions.push(h('button', { class: 'btn ghost small', disabled: busy, onclick: () => remove(a) }, icon('delete'), 'Remove'));
    else if (a.installed && a.how === 'located') actions.push(h('button', { class: 'btn ghost small', onclick: async () => { const r = await attempt(() => call('app_forget', { app: a.id })); if (r) { remember(r); draw(); } } }, 'Forget'));
    return h('div', { class: 'app-row' },
      h('div', { class: 'app-badge' }, icon(a.icon)),
      h('div', { class: 'stack', style: { gap: '4px' } },
        h('div', { class: 'row' }, h('h3', {}, a.name), status, a.update && h('span', { class: 'chip warm' }, 'Update available')),
        h('p', { class: 'soft' }, a.description),
        h('div', { class: 'row' }, how && h('span', { class: 'mono faint' }, how), latest)),
      h('div', { class: 'actions' }, actions),
      jobView(a.job));
  }

  function homeRow() {
    const u = homeUpdate.status;
    const latest = u?.latest && h('span', { class: 'mono soft' }, `GitHub: ${u.latest.version}${u.latest.prerelease ? ' (pre-release)' : ''}`);
    return h('div', { class: 'app-row' },
      h('div', { class: 'app-badge' }, icon('home')),
      h('div', { class: 'stack', style: { gap: '4px' } },
        h('div', { class: 'row' }, h('h3', {}, 'TempestHome'), h('span', { class: 'chip good' }, icon('check_circle'), `v${view.app.boot.version}`),
          u?.update && h('span', { class: 'chip warm' }, 'Update available')),
        h('p', { class: 'soft' }, 'This program: the hub of the Tempest apps.'),
        h('div', { class: 'row' }, h('span', { class: 'mono faint' }, u?.possible === false ? 'Run from source' : 'Updates itself'), latest)),
      h('div', { class: 'actions' }, updateButton()));
  }

  function draw() {
    header();
    fill(box, homeRow(), ...list.map(row));
    note.textContent = checked
      ? 'Versions come from github.com/FusRoDovah. Pre-releases are only offered when an app has no stable release.'
      : 'TempestHome only contacts GitHub when you press Check GitHub or Install.';
  }

  draw();
  view.add(box, note,
    h('section', { class: 'card', 'aria-label': 'Your shortcuts' },
      h('div', { class: 'card-head' }, h('h2', {}, icon('apps'), 'Your shortcuts')),
      shortcutList('applications', [['program', 'Program'], ['folder', 'Folder'], ['file', 'File'], ['link', 'Web address']], {
        empty: 'Add other programs, folders, files or web pages you open often. Pin favorites and sort them into categories.',
        searchable: true,
        openHint: 'A program is only started after you confirmed it once. TempestHome never runs anything you did not choose.' })));
  if (list.some((a) => a.job && !['done', 'failed'].includes(a.job.state))) watch();
  const redraw = () => { if (view.current()) draw(); };
  homeUpdate.listeners.add(redraw);
  return () => { if (poll) clearInterval(poll); homeUpdate.listeners.delete(redraw); };
}
