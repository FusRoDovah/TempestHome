// Theme Manager (spec sections 21, 22, 24, 25): modes, global theme, per-app themes, library, import/export.

import { call } from '../api.js';
import { attempt, confirmDialog, fill, formDialog, h, icon, toast } from '../dom.js';
import { isoDay, shortDate } from '../format.js';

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
      h('span', { class: 'mono soft' }, `${t.mode.toUpperCase()} · ${fonts[t.typography.heading].family}${t.builtIn ? '' : t.imported ? ' · IMPORTED' : ' · CUSTOM'}`),
      extra));
}

const TARGETS = [
  ['home', 'TempestHome only', 'Other apps keep their theme.'],
  ['app', 'One app', null],
  ['global-overrides', 'Every app, except apps with their own theme', 'Becomes the global theme. Apps you gave their own theme keep it.'],
  ['global', 'Every app', 'Becomes the global theme for all apps. Their own choices are kept and come back in another mode.'],
];

/**
 * Asks where to use a theme (spec section 25) and shows what changes before anything is changed.
 * Returns the new Theme Manager state, or null when cancelled.
 */
export async function applyDialog(themeId) {
  const state = await call('themes');
  const theme = state.themes.find((t) => t.id === themeId);
  if (!theme) return null;
  const apps = state.apps;
  const name = (id) => state.themes.find((t) => t.id === id)?.name ?? id;
  const usable = apps.filter((a) => a.id !== 'tempesthome' && theme.support[a.id] !== 'none');
  const appPick = h('select', { 'aria-label': 'App' }, usable.map((a) => h('option', { value: a.id }, a.name)));
  let target = 'home';
  const preview = h('div', { class: 'stack apply-preview', 'aria-live': 'polite' });

  function after() {
    const mode = target === 'global' ? 'global' : target === 'global-overrides' ? 'global-with-overrides'
      : state.mode === 'global' ? 'global-with-overrides' : state.mode;
    const changed = apps.filter((a) => {
      if (target === 'home') return a.id === 'tempesthome';
      if (target === 'app') return a.id === appPick.value;
      return target === 'global' || !(a.override && a.ownTheme);
    });
    return { mode, changed };
  }

  function drawPreview() {
    const { mode, changed } = after();
    const rows = changed.map((a) => {
      const support = theme.support[a.id];
      const same = a.theme === themeId;
      return h('div', { class: 'spread apply-row' },
        h('strong', {}, a.name),
        support === 'none' ? h('span', { class: 'faint' }, 'Keeps its own look: no theme support yet')
          : h('span', { class: same ? 'faint' : '' }, same ? 'Uses it already'
            : `${a.themeName} → ${theme.name}${support === 'partial' ? ' (partly)' : ''}`));
    });
    fill(preview, h('h3', {}, 'What changes'), rows,
      mode !== state.mode && h('p', { class: 'mono soft' }, `Theme mode: ${MODES[state.mode][1]} → ${MODES[mode][1]}`),
      target.startsWith('global') && state.global !== themeId && h('p', { class: 'mono soft' }, `Global theme: ${name(state.global)} → ${theme.name}`));
  }

  const choices = TARGETS.map(([key, label, hint]) => h('label', { class: 'apply-choice' },
    h('input', { type: 'radio', name: 'apply-target', value: key, checked: key === target ? true : null,
      disabled: key === 'app' && !usable.length ? true : null,
      onchange: () => { target = key; drawPreview(); } }),
    h('span', { class: 'stack', style: { gap: '2px' } }, h('strong', {}, label),
      key === 'app' ? (usable.length ? appPick : h('span', { class: 'soft' }, 'No other app can show this theme.')) : h('span', { class: 'soft' }, hint))));
  appPick.addEventListener('change', () => { target = 'app'; choices[1].querySelector('input').checked = true; drawPreview(); });
  drawPreview();
  return formDialog({
    title: `Use “${theme.name}”`, confirm: 'Apply', wide: true,
    body: [h('div', { class: 'stack', role: 'radiogroup', 'aria-label': 'Where to use it' }, choices), preview],
    submit: () => call('theme_apply', { theme: themeId, target, app: target === 'app' ? appPick.value : null }),
  });
}

/**
 * Reads a design exported from Google Stitch (only the file is read; nothing is sent anywhere) and, when it has
 * a dark and a light version, asks which one. Returns {name, variant} or null.
 */
export async function pickStitch() {
  const found = await attempt(() => call('theme_from_stitch'));
  if (!found) return null;
  if (found.variants.length === 1) return { name: found.name, variant: found.variants[0] };
  const choice = h('select', { 'aria-label': 'Version' }, found.variants.map((v) => h('option', { value: v.mode }, v.mode === 'dark' ? 'Dark' : 'Light')));
  const mode = await formDialog({ title: 'Which version?', confirm: 'Use it',
    body: [h('p', { class: 'soft' }, `“${found.name}” has a dark and a light version. A Tempest theme is one of them; you can import the other one as a second theme.`), choice],
    submit: () => choice.value });
  return mode ? { name: found.name, variant: found.variants.find((v) => v.mode === mode) } : null;
}

/** What was filled in or changed while reading the Stitch design. */
export function stitchNotes(notes) {
  if (!notes.length) { toast('Stitch design loaded. Nothing is saved yet.'); return; }
  confirmDialog({ title: 'Stitch design loaded', confirm: 'OK', cancel: null,
    body: [h('ul', { class: 'stack soft', style: { gap: '6px', paddingLeft: '18px' } }, notes.map((n) => h('li', {}, n))),
      h('p', { class: 'mono faint' }, 'Nothing is saved yet. Check the colors and the “Checks” tab, then save.')] });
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
    h('button', { class: 'btn', title: 'Start a new theme from a design exported from Google Stitch (code.html or ZIP)', onclick: async () => {
      const picked = await pickStitch();
      if (picked) openCreator({ stitch: picked });
    } }, icon('design_services'), 'From Stitch'),
    h('button', { class: 'btn', onclick: () => attempt(() => call('open_folder', { which: 'themes' })) }, icon('folder'), 'Theme folder'),
    h('button', { class: 'btn primary', onclick: () => openCreator({ preset: 'dark' }) }, icon('add'), 'Create theme'));

  function openCreator(startWith) {
    view.app.creatorStart = startWith;
    location.hash = '#/creator';
  }

  async function use(id) {
    const next = await applyDialog(id);
    if (next) { update(next); toast(`“${name(id)}” is in use.`); }
  }

  const settings = view.app.boot.settings;
  const changedOn = (stamp) => shortDate(isoDay(new Date(stamp)), settings, false);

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
      all: ['All', () => true], builtin: ['Built-in', (t) => t.builtIn], mine: ['My themes', (t) => !t.builtIn && !t.imported],
      imported: ['Imported', (t) => t.imported],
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
          h('span', { class: 'mono soft' }, `${sel.builtIn ? 'Built-in' : sel.imported ? 'Imported' : 'Custom'} · v${sel.version}`
            + `${sel.changed ? ` · changed ${changedOn(sel.changed)}` : ''}${sel.id === state.global ? ' · global theme' : ''}`),
          h('div', { class: 'row support-row', style: { marginTop: '6px' } }, state.apps.map((a) => {
            const [cls, sym, label] = COMPAT[sel.support[a.id] ?? 'none'];
            return h('span', { class: `chip soft ${cls}`, title: `${a.name}: ${label}` }, icon(sym), a.name.replace('Tempest', ''));
          }))),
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
          h('button', { class: 'btn primary small', onclick: () => use(sel.id) }, icon('check'), 'Use…'))),
      shown.length
        ? h('div', { class: 'theme-grid' }, shown.map((t) => themeCard(t, { selected: t.id === selected,
            onpick: () => { selected = t.id; drawLibrary(); },
            extra: t.id === state.global ? h('span', { class: 'chip fill' }, 'GLOBAL') : null })))
        : h('p', { class: 'muted-box soft' }, filter === 'mine' ? 'No themes of your own yet. Create one with “Create theme”.'
          : filter === 'imported' ? 'No imported themes yet. Import a .tempest-theme file with “Import theme”.' : 'Nothing here yet.'));
  }

  function draw() { drawModes(); drawApps(); drawLibrary(); }
  draw();
  view.add(modeBox, appsBox, libBox);
  view.onTheme(async () => { const next = await call('themes').catch(() => null); if (next && view.current()) { state = next; draw(); } });
  return null;
}
