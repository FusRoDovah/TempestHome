// VRChat Projects: the windows for a project's packages, the package lists and vrc-get itself.
// Every change is done by vrc-get (services/vrcget.py); TempestHome only asks it and shows the result.

import { call } from '../api.js';
import { attempt, confirmDialog, fill, h, icon, inputOf, toast } from '../dom.js';

/** A window that stays open while its content changes. Resolves when it is closed. */
function panel(title) {
  let close;
  const done = new Promise((resolve) => { close = resolve; });
  const previous = document.activeElement;
  const content = h('div', { class: 'stack' });
  const heading = h('h2', {}, title);
  const finish = () => { scrim.remove(); document.removeEventListener('keydown', keys); previous?.focus?.(); close(); };
  const closer = h('button', { type: 'button', class: 'btn', onclick: finish }, 'Close');
  const scrim = h('div', { class: 'scrim', onclick: (e) => { if (e.target === scrim && !win.busy) finish(); } },
    h('div', { class: 'dialog wide', role: 'dialog', 'aria-modal': 'true', 'aria-label': title }, heading, content,
      h('div', { class: 'actions' }, closer)));
  // Escape belongs to the window on top (a confirmation may be open above this one).
  const keys = (e) => { if (e.key === 'Escape' && !win.busy && [...document.querySelectorAll('.scrim')].pop() === scrim) finish(); };
  document.addEventListener('keydown', keys);
  document.body.append(scrim);
  const win = { content, done, heading, busy: false, closer, close: finish };
  closer.focus();
  return win;
}

/** The note and button shown wherever vrc-get is needed but missing. */
export function toolNote(tool, onChange) {
  if (tool.installed) return null;
  return h('div', { class: 'muted-box stack' },
    h('p', { class: 'soft' }, 'Adding, updating and removing packages is done by vrc-get, a free, open-source tool (MPL-2.0) that works next to the Creator Companion. ',
      'TempestHome downloads it from GitHub (about 11 MB), checks it against the published checksum, and keeps it in its programs folder.'),
    h('div', { class: 'row' }, h('button', { class: 'btn primary', onclick: async (e) => {
      const button = e.currentTarget;
      button.disabled = true;
      const next = await attempt(() => call('vrcget_download'));
      button.disabled = false;
      if (next) { toast(`vrc-get ${next.version ?? ''} is ready.`); onChange(next); }
    } }, icon('download'), 'Download vrc-get'),
    h('button', { class: 'btn ghost', onclick: () => attempt(() => call('open_link', { url: 'https://github.com/vrc-get/vrc-get' })) }, icon('open_in_new'), 'About vrc-get')));
}

export async function packagesWindow(project) {
  let state = await attempt(() => call('vrchat_packages', { path: project.path }));
  if (!state) return;
  let updates = null;          // name -> newer version, after "Check for updates"
  let mode = 'list';
  let catalog = null;
  let search = '';
  const win = panel(`Packages: ${project.name}`);
  const status = h('span', { class: 'mono soft' });

  async function run(work, working, message) {
    if (win.busy) return undefined;
    win.busy = true;
    win.closer.disabled = true;
    status.textContent = working;
    draw();
    try {
      const next = await attempt(work);
      if (next) { if (message) toast(message); }
      return next;
    } finally {
      win.busy = false;
      win.closer.disabled = false;
      status.textContent = '';
      draw();
    }
  }

  async function check() {
    const next = await run(() => call('vrchat_outdated', { path: project.path }), 'Looking for updates…');
    if (next) { state = next; updates = next.updates; draw(); }
  }

  async function change(name, args, working, message, after) {
    const next = await run(() => call(name, { path: project.path, ...args }), working, message);
    if (next) { state = next; after?.(); draw(); }
  }

  const update = (p) => change('vrchat_upgrade', { package: p.name }, `Updating ${p.display}…`, `${p.display} is updated.`,
    () => { if (updates) delete updates[p.name]; });
  const updateAll = () => change('vrchat_upgrade', {}, 'Updating every package…', 'Every package is up to date.', () => { updates = {}; });
  const add = (c) => change('vrchat_install', { package: c.name }, `Adding ${c.display}…`, `${c.display} is added.`, () => { mode = 'list'; });

  async function remove(p) {
    const yes = await confirmDialog({ title: `Remove ${p.display}?`, danger: true, confirm: 'Remove',
      body: h('p', { class: 'soft' }, `${p.display} is taken out of “${project.name}”. Anything in your scenes that uses it stops working until it is added again.`) });
    if (yes) await change('vrchat_remove', { package: p.name }, `Removing ${p.display}…`, `${p.display} is removed.`, () => { if (updates) delete updates[p.name]; });
  }

  function row(p) {
    const newer = updates?.[p.name];
    const blocked = p.needed_by.length ? `Needed by ${p.needed_by.map((n) => state.packages.find((x) => x.name === n)?.display ?? n).join(', ')}` : null;
    return h('div', { class: 'package-row' },
      h('div', { class: 'grow-col' },
        h('div', { class: 'row' }, h('strong', { class: 'clip', title: p.description || p.display }, p.display),
          newer && h('span', { class: 'chip accent' }, `${newer} available`),
          !p.direct && h('span', { class: 'chip faint', title: blocked ?? '' }, 'added for another package'),
          p.missing && h('span', { class: 'chip bad', title: 'The package’s folder is missing. Update all puts it back.' }, 'files missing')),
        h('div', { class: 'mono faint clip' }, p.name)),
      h('span', { class: 'mono soft' }, p.version),
      h('div', { class: 'row package-actions' },
        newer && h('button', { class: 'btn small', disabled: win.busy || !state.tool.installed, onclick: () => update(p) }, icon('upgrade'), 'Update'),
        p.direct && h('button', { class: 'btn ghost icon-only', disabled: win.busy || !!blocked || !state.tool.installed,
          title: blocked ?? `Remove ${p.display}`, 'aria-label': `Remove ${p.display}`, onclick: () => remove(p) }, icon('delete'))));
  }

  function listView() {
    const count = updates ? Object.keys(updates).length : 0;
    return [
      toolNote(state.tool, (tool) => { state.tool = tool; draw(); }),
      h('div', { class: 'row' },
        h('button', { class: 'btn', disabled: win.busy || !state.tool.installed, onclick: check, title: 'vrc-get refreshes the package lists online first' },
          icon('travel_explore'), 'Check for updates'),
        count > 0 && h('button', { class: 'btn primary', disabled: win.busy, onclick: updateAll }, icon('upgrade'), `Update all (${count})`),
        h('button', { class: 'btn', disabled: win.busy || !state.tool.installed, onclick: () => { mode = 'add'; draw(); } }, icon('add'), 'Add package'),
        h('span', { class: 'grow' }), status),
      updates && !count && !win.busy && h('p', { class: 'mono soft' }, 'Every package is up to date.'),
      project.open && h('p', { class: 'muted-box soft' }, 'This project is open in Unity. Close it there before changing packages.'),
      h('div', { class: 'package-list' }, state.packages.length ? state.packages.map(row) : h('p', { class: 'soft' }, 'This project has no VRChat packages.')),
    ];
  }

  function addView() {
    if (!catalog) {
      attempt(() => call('vrchat_catalog')).then((items) => { catalog = items ?? []; draw(); });
      return [h('p', { class: 'soft' }, 'Reading the package lists…')];
    }
    const have = new Set(state.packages.map((p) => p.name));
    const q = search.toLowerCase();
    const shown = catalog.filter((c) => !q || [c.display, c.name, c.description, c.author, c.repo].join(' ').toLowerCase().includes(q));
    const input = inputOf('search', search, { placeholder: 'Search packages', 'aria-label': 'Search packages', class: 'grow' });
    input.addEventListener('input', () => { search = input.value; const at = input.selectionStart; draw(); const again = win.content.querySelector('input[type=search]'); again.focus(); again.setSelectionRange(at, at); });
    return [
      h('div', { class: 'row' }, h('button', { class: 'btn ghost', disabled: win.busy, onclick: () => { mode = 'list'; draw(); } }, icon('arrow_back'), 'Back'),
        input, status),
      h('p', { class: 'mono faint' }, `${catalog.length} packages in your package lists. The newest version that fits the project is added, with what it needs.`),
      h('div', { class: 'package-list' }, shown.length ? shown.map((c) => h('div', { class: 'package-row' },
        h('div', { class: 'grow-col' }, h('strong', { class: 'clip', title: c.display }, c.display),
          c.description && h('div', { class: 'soft clamp' }, c.description),
          h('div', { class: 'mono faint clip' }, [c.name, c.author, c.repo].filter(Boolean).join(' · '))),
        h('span', { class: 'mono soft' }, c.version),
        have.has(c.name) ? h('span', { class: 'chip soft' }, 'In project')
          : h('button', { class: 'btn small primary', disabled: win.busy, onclick: () => add(c) }, icon('add'), 'Add')))
        : h('p', { class: 'soft' }, 'No package matches.')),
    ];
  }

  function draw() {
    fill(win.content, mode === 'add' ? addView() : listView());
  }

  draw();
  await win.done;
}

export async function listsWindow(initialTool) {
  let repos = await attempt(() => call('vrchat_repos'));
  if (!repos) return initialTool;
  let tool = initialTool;
  const win = panel('Package lists');
  const KINDS = { official: 'VRChat', curated: 'VRChat curated', user: 'Added by you' };

  async function run(work, message) {
    if (win.busy) return undefined;
    win.busy = true; win.closer.disabled = true; draw();
    try {
      const next = await attempt(work);
      if (next && message) toast(message);
      return next;
    } finally { win.busy = false; win.closer.disabled = false; draw(); }
  }

  function draw() {
    const url = inputOf('url', '', { placeholder: 'https://… address of a VPM package list', 'aria-label': 'Package list address', class: 'grow' });
    const addList = async () => {
      const next = await run(() => call('vrchat_repo_add', { url: url.value }), 'The package list is added.');
      if (next) { repos = next; draw(); }
    };
    url.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); addList(); } });
    fill(win.content,
      h('p', { class: 'soft' }, 'The lists packages come from. The Creator Companion uses the same lists, so a change here shows up there too.'),
      h('div', { class: 'package-list' }, repos.map((r) => h('div', { class: 'package-row four' },
        h('div', { class: 'grow-col' }, h('strong', { class: 'clip', title: r.name }, r.name), h('div', { class: 'mono faint clip', title: r.url }, r.url)),
        h('span', { class: 'chip soft' }, KINDS[r.kind]),
        h('span', { class: 'mono soft' }, `${r.packages} ${r.packages === 1 ? 'package' : 'packages'}`),
        r.kind === 'user' ? h('button', { class: 'btn ghost icon-only', disabled: win.busy || !tool.installed, title: `Remove ${r.name}`, 'aria-label': `Remove ${r.name}`,
          onclick: async () => {
            if (!await confirmDialog({ title: `Remove “${r.name}”?`, confirm: 'Remove', danger: true,
              body: h('p', { class: 'soft' }, 'Its packages can no longer be added or updated. Projects that use them keep them.') })) return;
            const next = await run(() => call('vrchat_repo_remove', { repo: r.id }), 'The package list is removed.');
            if (next) { repos = next; draw(); }
          } }, icon('delete')) : h('span', { class: 'package-actions' })))),
      tool.installed && h('div', { class: 'row' }, url, h('button', { class: 'btn', disabled: win.busy, onclick: addList }, icon('add'), 'Add list')),
      toolNote(tool, (next) => { tool = next; draw(); }),
      tool.installed && h('div', { class: 'muted-box row' },
        h('span', { class: 'grow mono soft' }, `vrc-get ${tool.version ?? ''}`, tool.own ? ', downloaded by TempestHome' : ` at ${tool.path}`,
          tool.update ? ` · ${tool.latest} is out` : tool.latest && tool.own ? ' · up to date' : ''),
        tool.own && h('button', { class: 'btn small', disabled: win.busy, onclick: async () => {
          const next = await run(() => call(tool.update ? 'vrcget_download' : 'vrcget_check'), null);
          if (next) { const was = tool; tool = next; draw(); if (was.update) toast(`vrc-get ${next.version} is ready.`); else if (!next.update) toast('vrc-get is up to date.'); }
        } }, icon(tool.update ? 'download' : 'refresh'), tool.update ? `Update to ${tool.latest}` : 'Check for updates'),
        tool.own && h('button', { class: 'btn small ghost danger-text', disabled: win.busy, onclick: async () => {
          if (!await confirmDialog({ title: 'Remove vrc-get?', confirm: 'Remove', danger: true,
            body: h('p', { class: 'soft' }, 'Package changes are not possible until it is downloaded again. Your projects are not touched.') })) return;
          const next = await run(() => call('vrcget_remove'), 'vrc-get is removed.');
          if (next) { tool = next; draw(); }
        } }, 'Remove')));
  }

  draw();
  await win.done;
  return tool;
}
