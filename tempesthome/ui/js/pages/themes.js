// Theme Manager (spec sections 21, 22, 24, 25): modes, global theme, per-app themes, library, import/export.

import { call } from '../api.js';
import { attempt, confirmDialog, fill, h, icon, toast } from '../dom.js';

const MODES = {
  'global-with-overrides': ['layers', 'Global with overrides', 'One theme everywhere; selected apps can use their own. Recommended.'],
  global: ['public', 'Global', 'Every Tempest app uses the global theme. Per-app choices are kept for later.'],
  individual: ['tune', 'Individual', 'Each app uses its own theme, or Default if none is chosen.'],
};
const COMPAT = {
  full: ['good', 'check_circle', 'Supported'],
  partial: ['warm', 'contrast', 'Partly supported'],
  none: ['faint', 'block', 'Not supported yet'],
};

/** A small live preview card of a theme, drawn with the theme's own colors. */
export function themeCard(t, { selected = false, onpick, extra = null } = {}) {
  const c = t.colors;
  const r = t.shape.roundness;
  const fonts = window.TempestThemeData.fonts;
  const preview = h('div', { class: 'theme-preview', style: { background: c.background } },
    h('div', { class: 'swatches' }, [c.primary, c.secondary, c.accent].map((col) => h('span', { style: { background: col } }))),
    h('div', { class: 'mini', style: { background: c.surface, border: `${t.shape.borderWidth}px solid ${c.border}`, borderRadius: `${r * 1.5}px` } },
      h('span', { class: 'mini-dot', style: { background: c.primary } }),
      h('span', { class: 'mini-bar', style: { background: c.onSurface } }),
      h('span', { class: 'mini-btn', style: { background: c.primary, color: c.background, borderRadius: `${r}px`,
        fontFamily: `"${fonts[t.typography.heading].family}", sans-serif` } }, 'Aa')));
  return h('button', { type: 'button', class: 'theme-card', 'aria-pressed': String(selected), onclick: onpick, title: t.motifLabel || t.name },
    preview,
    h('div', { class: 'theme-info' },
      h('span', { class: 'name' }, h('span', {}, t.name), t.favorite && h('span', { class: 'fav' }, icon('star', true))),
      h('span', { class: 'mono soft' }, `${t.mode.toUpperCase()} · ${fonts[t.typography.heading].family}${t.builtIn ? '' : ' · CUSTOM'}`),
      extra));
}

export async function themes(view) {
  let state = await call('themes');
  let filter = 'all';
  let selected = state.global;
  if (!view.current()) return null;

  const modeBox = h('section', { class: 'card' });
  const appsBox = h('section', { class: 'card' });
  const libBox = h('section', { class: 'card' });

  const name = (id) => state.themes.find((t) => t.id === id)?.name ?? id;
  const update = (next) => { if (next) { state = next; draw(); } };

  view.header('Theme Manager', 'Create once, use in every Tempest app',
    h('button', { class: 'btn', onclick: async () => {
      const r = await attempt(() => call('theme_import'));
      if (r) { const { imported, ...rest } = r; update(rest); if (imported) toast(`Imported “${imported.name}”.`); }
    } }, icon('file_open'), 'Import theme'),
    h('button', { class: 'btn', onclick: () => attempt(() => call('open_folder', { which: 'themes' })) }, icon('folder'), 'Theme folder'),
    h('button', { class: 'btn primary', onclick: () => openCreator({ preset: 'dark' }) }, icon('add'), 'Create theme'));

  function openCreator(startWith) {
    view.app.creatorStart = startWith;
    location.hash = '#/creator';
  }

  async function setGlobal(id) {
    const ok = await confirmDialog({
      title: `Use “${name(id)}” everywhere?`,
      body: h('p', { class: 'soft' }, state.mode === 'individual'
        ? 'In Individual mode, apps keep their own themes. The global theme is used when you switch back to a global mode.'
        : `Every Tempest app that follows the global theme switches to “${name(id)}”. Apps with their own theme keep it.`),
      confirm: 'Apply globally',
    });
    if (ok) update(await attempt(() => call('theme_global', { theme: id })));
  }

  function drawModes() {
    fill(modeBox,
      h('div', { class: 'card-head' }, h('h2', {}, icon('settings_suggest'), 'Theme mode')),
      h('div', { class: 'mode-cards' }, Object.entries(MODES).map(([key, [sym, title, text]]) =>
        h('button', { type: 'button', class: 'mode-card', 'aria-pressed': String(state.mode === key),
          onclick: async () => update(await attempt(() => call('theme_mode', { mode: key }))) },
        h('strong', {}, icon(sym), title), h('span', { class: 'soft' }, text)))));
  }

  function drawApps() {
    const options = (current) => [h('option', { value: '' }, 'Follow global theme'),
      ...state.themes.map((t) => h('option', { value: t.id, selected: t.id === current ? true : null }, t.name))];
    fill(appsBox,
      h('div', { class: 'card-head' }, h('h2', {}, icon('apps'), 'Themes per app'),
        h('span', { class: 'mono soft' }, `Global: ${name(state.global)}`)),
      h('table', { class: 'list' },
        h('thead', {}, h('tr', {}, h('th', {}, 'App'), h('th', {}, 'Status'), h('th', {}, 'Uses'), h('th', {}, 'Theme support'), h('th', {}, 'Choose'))),
        h('tbody', {}, state.apps.map((a) => {
          const [cls, sym, label] = COMPAT[a.compat.status];
          const own = a.override || state.mode === 'individual' ? a.ownTheme : null;
          const select = h('select', { 'aria-label': `Theme for ${a.name}`, disabled: state.mode === 'global' ? true : null,
            onchange: async (e) => update(await attempt(() => call('theme_app', { app: a.id, theme: e.target.value || null }))) }, options(own));
          const uses = a.follows ? 'Follows global' : a.reason === 'app-default' ? 'App default' : 'Own theme';
          return h('tr', {},
            h('td', {}, h('strong', {}, a.name)),
            h('td', {}, a.installed ? h('span', { class: 'good' }, 'Installed') : h('span', { class: 'faint' }, 'Not installed')),
            h('td', {}, h('div', {}, a.themeName), h('div', { class: 'mono faint' }, uses)),
            h('td', { title: a.compat.unsupported.length ? `Not supported: ${a.compat.unsupported.map((f) => a.compat.labels[f]).join(', ')}` : '' },
              h('span', { class: cls }, icon(sym), ' ', label)),
            h('td', {}, select));
        }))),
      h('p', { class: 'mono faint', style: { marginTop: '12px' } },
        state.mode === 'global' ? 'Global mode: per-app choices are kept and come back when you switch modes.'
          : 'Apps marked “Not supported yet” keep their own look until they receive the shared theme system.'));
  }

  function drawLibrary() {
    const lists = {
      all: ['All', () => true], builtin: ['Built-in', (t) => t.builtIn], mine: ['My themes', (t) => !t.builtIn],
      recent: ['Recently used', (t) => state.recent.includes(t.id)], favorites: ['Favorites', (t) => t.favorite],
    };
    let shown = state.themes.filter(lists[filter][1]);
    if (filter === 'recent') shown = state.recent.map((id) => state.themes.find((t) => t.id === id)).filter(Boolean);
    const sel = state.themes.find((t) => t.id === selected) ?? state.themes[0];
    fill(libBox,
      h('div', { class: 'card-head' }, h('h2', {}, icon('style'), 'Theme library'),
        h('div', { class: 'segmented', role: 'group', 'aria-label': 'Show' }, Object.entries(lists).map(([key, [label]]) =>
          h('button', { type: 'button', 'aria-pressed': String(filter === key), onclick: () => { filter = key; drawLibrary(); } }, label)))),
      sel && h('div', { class: 'spread', style: { marginBottom: '14px' } },
        h('div', {}, h('strong', {}, sel.name), ' ',
          h('span', { class: 'mono soft' }, `${sel.builtIn ? 'Built-in' : 'Custom'} · v${sel.version}${sel.id === state.global ? ' · global theme' : ''}`)),
        h('div', { class: 'row' },
          h('button', { class: 'btn small', onclick: async () => update(await attempt(() => call('theme_favorite', { theme: sel.id, on: !sel.favorite }))) },
            icon('star', sel.favorite), sel.favorite ? 'Unfavorite' : 'Favorite'),
          h('button', { class: 'btn small', onclick: () => openCreator({ theme: sel.id, copy: sel.builtIn }) },
            icon(sel.builtIn ? 'content_copy' : 'edit'), sel.builtIn ? 'Customize a copy' : 'Edit'),
          h('button', { class: 'btn small', onclick: async () => { const f = await attempt(() => call('theme_export', { theme: sel.id })); if (f) toast(`Saved ${f}`); } },
            icon('ios_share'), 'Export'),
          !sel.builtIn && h('button', { class: 'btn ghost small', onclick: async () => {
            if (await confirmDialog({ title: `Delete “${sel.name}”?`, body: h('p', { class: 'soft' }, 'The theme file is removed from the shared theme folder.'), confirm: 'Delete', danger: true })) {
              update(await attempt(() => call('theme_delete', { theme: sel.id })));
            }
          } }, icon('delete'), 'Delete'),
          h('button', { class: 'btn primary small', disabled: sel.id === state.global, onclick: () => setGlobal(sel.id) }, icon('public'), 'Use everywhere'))),
      shown.length
        ? h('div', { class: 'theme-grid' }, shown.map((t) => themeCard(t, { selected: t.id === selected,
            onpick: () => { selected = t.id; drawLibrary(); },
            extra: t.id === state.global ? h('span', { class: 'chip fill' }, 'GLOBAL') : null })))
        : h('p', { class: 'muted-box soft' }, filter === 'mine' ? 'No custom themes yet. Create one with “Create theme”, or import a .tempest-theme file.' : 'Nothing here yet.'));
  }

  function draw() { drawModes(); drawApps(); drawLibrary(); }
  draw();
  view.add(modeBox, appsBox, libBox);
  view.onTheme(async () => { const next = await call('themes').catch(() => null); if (next && view.current()) { state = next; draw(); } });
  return null;
}
