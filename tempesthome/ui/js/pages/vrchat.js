// VRChat projects (IDEAS.md): the avatar and world projects the VRChat Creator Companion knows, read from
// its files and the Unity Hub's. Nothing of theirs is changed. A project opens in its own Unity version.

import { call } from '../api.js';
import { attempt, bytes, fill, h, icon, inputOf, select, toast } from '../dom.js';
import { isoDay, relativeDay } from '../format.js';

const KIND = { avatar: ['Avatar', 'person'], world: ['World', 'public'], unknown: ['Other', 'deployed_code'] };
const SORTS = [['recent', 'Last opened'], ['name', 'Name'], ['unity', 'Unity version']];

export async function vrchat(view) {
  const settings = view.app.boot.settings;
  let state = await call('vrchat');
  if (!view.current()) return null;
  const ui = { kind: '', search: '', sort: 'recent' };
  const shown = new Set();   // projects whose packages are unfolded

  const stats = h('div', { class: 'stat-row' });
  const bar = h('div', { class: 'row filters' });
  const list = h('div', {});
  view.add(stats, bar, list);

  const reload = async (message) => {
    const next = await attempt(() => call('vrchat'));
    if (next) { state = next; draw(); if (message) toast(message); }
  };

  async function open(p) {
    const next = await attempt(() => call('vrchat_open', { path: p.path }));
    if (next) { state = next; draw(); toast(`${p.name} is opening in Unity ${p.unity}.`); }
  }

  function header() {
    const req = state.requirement;
    view.header('VRChat Projects',
      !state.vcc ? 'The VRChat Creator Companion was not found'
        : req ? `VRChat SDK ${req.sdk} needs Unity ${req.unity}` : `${state.projects.length} projects from the Creator Companion`,
      h('button', { class: 'btn', onclick: () => reload('The list is up to date.'), title: 'Read the Creator Companion’s list again' }, icon('refresh'), 'Refresh'));
  }

  function why(p) {
    if (!p.exists) return 'The folder could not be found';
    if (p.open) return 'Already open in Unity';
    if (!p.unity) return 'Its Unity version is not known';
    if (!p.editor) return `Unity ${p.unity} is not installed. Install it with the Unity Hub.`;
    return null;
  }

  function row(p) {
    const [kindName, kindIcon] = KIND[p.kind] ?? ['Missing', 'folder_off'];
    const blocked = why(p);
    const req = state.requirement;
    const unfolded = shown.has(p.path);
    return h('article', { class: 'project-row' },
      h('span', { class: p.exists ? 'project-icon' : 'project-icon bad', title: kindName }, icon(kindIcon)),
      h('div', { class: 'grow-col stack project-main' },
        h('div', { class: 'row' }, h('strong', { class: 'clip', title: p.name }, p.name),
          p.favorite && icon('star', true),
          p.open && h('span', { class: 'chip accent' }, icon('radio_button_checked'), 'Open in Unity'),
          !p.exists && h('span', { class: 'chip bad' }, 'Folder missing')),
        h('div', { class: 'mono faint clip', title: p.path }, p.path),
        p.exists && h('div', { class: 'row' },
          h('span', { class: 'chip soft' }, kindName),
          p.unity && h('span', { class: p.unity_ok ? (p.editor ? 'chip soft' : 'chip warm') : 'chip bad',
            title: !p.unity_ok && req ? `VRChat needs Unity ${req.unity} to upload. Migrate it in the Creator Companion.`
              : !p.editor ? `Unity ${p.unity} is not installed` : 'Unity version' }, `Unity ${p.unity}`),
          p.sdk && h('span', { class: p.sdk_old ? 'chip warm' : 'chip soft', title: p.sdk_old && req ? `VRChat SDK ${req.sdk} is out` : 'VRChat SDK' },
            `SDK ${p.sdk}`),
          p.packages.length > 0 && h('button', { type: 'button', class: 'chip tag', 'aria-expanded': String(unfolded),
            onclick: () => { if (unfolded) shown.delete(p.path); else shown.add(p.path); drawList(); } },
          `${p.packages.length} ${p.packages.length === 1 ? 'package' : 'packages'}`, icon(unfolded ? 'expand_less' : 'expand_more')),
          p.size && h('span', { class: 'mono faint' }, bytes(p.size))),
        unfolded && h('div', { class: 'project-packages' }, p.packages.map((k) => h('div', { class: 'spread' },
          h('span', { class: 'mono clip', title: k.name }, k.name), h('span', { class: 'mono soft' }, k.version))))),
      h('div', { class: 'project-side' },
        h('span', { class: 'mono faint' }, p.last_opened ? relativeDay(isoDay(new Date(p.last_opened)), settings) : 'Never opened'),
        h('div', { class: 'row' },
          p.exists && h('button', { class: 'btn ghost icon-only', title: 'Show in Explorer', 'aria-label': `Show ${p.name} in Explorer`,
            onclick: () => attempt(() => call('vrchat_folder', { path: p.path })) }, icon('folder_open')),
          h('button', { class: 'btn primary small', disabled: !!blocked, title: blocked ?? `Open in Unity ${p.unity}`, onclick: () => open(p) },
            icon('play_arrow'), 'Open'))));
  }

  function draw() {
    header();
    if (!state.vcc) {
      fill(stats);
      fill(bar);
      fill(list, h('div', { class: 'muted-box soft empty' },
        h('p', {}, 'TempestHome shows the projects of the VRChat Creator Companion (VCC). Install it, create or add a project there, then refresh this page.'),
        h('button', { class: 'btn', onclick: () => attempt(() => call('open_link', { url: 'https://vrchat.com/home/download' })) }, icon('open_in_new'), 'Get the Creator Companion')));
      return;
    }
    const all = state.projects;
    const count = (f) => all.filter(f).length;
    fill(stats, ...[['Projects', all.length, 'view_in_ar'], ['Avatars', count((p) => p.kind === 'avatar'), 'person'],
      ['Worlds', count((p) => p.kind === 'world'), 'public'],
      ['Old Unity', count((p) => p.exists && !p.unity_ok), 'warning']].map(([label, value, sym]) =>
      h('div', { class: 'stat' }, icon(sym), h('div', {}, h('strong', {}, String(value)), h('span', { class: 'mono soft' }, label)))));
    const search = inputOf('search', ui.search, { placeholder: 'Search projects or packages', 'aria-label': 'Search projects', class: 'grow' });
    search.addEventListener('input', () => { ui.search = search.value; drawList(); });
    fill(bar,
      h('div', { class: 'segmented', role: 'group', 'aria-label': 'Kind' },
        [['', 'All'], ['avatar', 'Avatars'], ['world', 'Worlds']].map(([k, n]) => h('button', { type: 'button', 'aria-pressed': String(ui.kind === k),
          onclick: () => { ui.kind = k; draw(); } }, n))),
      search,
      select(SORTS, ui.sort, { 'aria-label': 'Sort by', onchange: (e) => { ui.sort = e.target.value; drawList(); } }));
    drawList();
  }

  function drawList() {
    const q = ui.search.toLowerCase();
    const items = state.projects.filter((p) => (!ui.kind || p.kind === ui.kind)
      && (!q || [p.name, p.path, p.unity, ...p.packages.map((k) => k.name)].join(' ').toLowerCase().includes(q)));
    if (ui.sort === 'name') items.sort((a, b) => a.name.localeCompare(b.name));
    if (ui.sort === 'unity') items.sort((a, b) => (b.unity ?? '').localeCompare(a.unity ?? '', undefined, { numeric: true }) || a.name.localeCompare(b.name));
    fill(list, items.length ? h('section', { class: 'card' }, items.map(row))
      : h('div', { class: 'muted-box soft empty' }, h('p', {}, state.projects.length ? 'No project matches.'
        : 'The Creator Companion has no projects yet. Create or add one there, then refresh this page.')));
  }

  draw();
  return null;
}
