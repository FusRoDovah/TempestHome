// Shared parts of the library pages: ratings, covers, money, time, shortcut lists and shared activity.

import { call } from './api.js';
import { attempt, confirmDialog, field, fill, formDialog, h, icon, inputOf, select, toast } from './dom.js';
import { shortDate } from './format.js';

/** 1..10 as stars (10 = five stars). */
export function stars(rating) {
  if (!rating) return null;
  const full = Math.floor(rating / 2);
  return h('span', { class: 'stars', title: `${rating / 2} of 5 stars`, 'aria-label': `${rating / 2} of 5 stars` },
    Array.from({ length: 5 }, (_, i) => starIcon(i, full, rating)));
}
function starIcon(i, full, rating) {
  const half = i === full && rating % 2 === 1;
  const on = i < full || half;
  const el = icon(half ? 'star_half' : 'star', on);
  if (!on) el.classList.add('off');
  return el;
}

export function ratingPicker(value) {
  const options = [['', 'No rating']];
  for (let r = 10; r >= 1; r--) options.push([r, `${'★'.repeat(Math.floor(r / 2))}${r % 2 ? '½' : ''} (${r / 2})`]);
  return select(options, value ?? '', { 'aria-label': 'Rating' });
}

/** A cover picture from TempestHome's data folder, or a symbol. A square picture (a game's icon)
 *  is shown whole in the middle instead of cut to the cover's shape. */
export function cover(name, symbol, label) {
  return name
    ? h('img', { class: 'cover', src: `img/${name}`, alt: label ? `Cover of ${label}` : '', loading: 'lazy',
      onload: (e) => { const img = e.target; if (img.naturalWidth >= img.naturalHeight * 0.9) img.classList.add('square'); } })
    : h('div', { class: 'cover none', 'aria-hidden': 'true' }, icon(symbol));
}

export function hours(minutes) {
  if (!minutes) return '0 h';
  if (minutes < 60) return `${minutes} min`;
  const tenths = Math.round(minutes / 6) / 10;
  return `${Number.isInteger(tenths) ? tenths : tenths.toFixed(1)} h`;
}

/** Hidden amounts are shown again until the page changes when this is set. */
export const shown = { amounts: false };

/** Cents in the chosen currency, or dots when amounts are hidden (Settings → Finance). */
export function money(cents, settings, sign = false) {
  if (settings.hide_amounts && !shown.amounts) return '•••••';
  const text = new Intl.NumberFormat(undefined, { style: 'currency', currency: settings.currency || 'EUR' }).format(Math.abs(cents) / 100);
  return sign && cents < 0 ? `−${text}` : sign && cents > 0 ? `+${text}` : text;
}

export const plainAmount = (cents) => (cents / 100).toFixed(2);

export function progressBar(percent, label) {
  const p = Math.max(0, Math.min(100, percent ?? 0));
  return h('div', { class: 'progress', role: 'progressbar', 'aria-valuenow': p, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-label': label },
    h('span', { style: { width: `${p}%` } }));
}

/** Asks before a program starts for the first time. */
export async function confirmProgram(program) {
  return confirmDialog({
    title: 'Start this program?',
    body: [h('p', { class: 'soft' }, 'TempestHome starts it now and, from now on, without asking again.'),
      h('p', { class: 'mono' }, program),
      h('p', { class: 'mono faint' }, 'Only start programs you trust.')],
    confirm: 'Start',
  });
}

export const KIND_ICON = { program: 'apps', file: 'description', folder: 'folder', link: 'link' };

/** Opens a shortcut; a program asks once before its first start. The answer holds the module's new list. */
export async function openShortcut(s) {
  let answer = await attempt(() => call('shortcut_open', { shortcut: s.id }));
  if (answer?.confirm) {
    if (!await confirmProgram(answer.program)) return null;
    answer = await attempt(() => call('shortcut_open', { shortcut: s.id, trust: true }));
  }
  return answer ?? null;
}

/**
 * The shortcut list of a module: add, open, rename, categories, pin, reorder, remove.
 * kinds: which kinds can be added, e.g. [['file', 'File'], ['folder', 'Folder'], ['link', 'Web address']].
 */
export function shortcutList(module, kinds, { empty, searchable = false, openHint = null } = {}) {
  const box = h('div', { class: 'stack' });
  let list = [];
  let query = '';
  let category = '';

  async function load() { const got = await attempt(() => call('shortcuts', { module })); if (got) { list = got; draw(); } }

  async function add(kind) {
    let target = null;
    if (kind === 'link') {
      const url = inputOf('url', '', { placeholder: 'https://…', required: true });
      const name = inputOf('text', '', { placeholder: 'Optional', maxlength: 120 });
      const done = await formDialog({ title: 'Add a web address', confirm: 'Add', body: [field('Address', url), field('Name', name)],
        submit: () => call('shortcut_add', { module, kind, target: url.value, title: name.value }) });
      if (done) { list = done; draw(); toast('Shortcut added.'); }
      return;
    }
    const got = await attempt(() => call('shortcut_add', { module, kind, target }));
    if (got) { const added = got.length > list.length; list = got; draw(); if (added) toast('Shortcut added.'); }
  }

  async function open(s) {
    const answer = await openShortcut(s);
    if (answer) { list = answer.list; draw(); }
  }

  async function edit(s) {
    const title = inputOf('text', s.title, { maxlength: 120, required: true });
    const cat = inputOf('text', s.category, { maxlength: 40, list: `cats-${module}` });
    const pinned = h('input', { type: 'checkbox', checked: s.pinned ? true : null });
    const done = await formDialog({
      title: 'Edit shortcut', body: [field('Name', title), field('Category', cat), h('label', { class: 'row' }, pinned, 'Pin to the top'),
        h('datalist', { id: `cats-${module}` }, [...new Set(list.map((x) => x.category).filter(Boolean))].map((c) => h('option', { value: c }))),
        h('p', { class: 'mono faint' }, s.target)],
      extra: [{ label: 'Remove', icon: 'delete', danger: true, run: async () => {
        if (!await confirmDialog({ title: `Remove “${s.title}”?`, body: h('p', { class: 'soft' }, 'Only the shortcut is removed. The file or program stays where it is.'), confirm: 'Remove', danger: true })) return undefined;
        return call('shortcut_delete', { shortcut: s.id });
      } }],
      submit: () => call('shortcut_save', { shortcut: { id: s.id, title: title.value, category: cat.value, pinned: pinned.checked } }),
    });
    if (done) { list = done; draw(); }
  }

  async function move(s, step) {
    const got = await attempt(() => call('shortcut_move', { shortcut: s.id, step }));
    if (got) { list = got; draw(); }
  }

  function draw() {
    const categories = [...new Set(list.map((s) => s.category).filter(Boolean))].sort();
    const search = inputOf('search', query, { placeholder: 'Search shortcuts', 'aria-label': 'Search shortcuts' });
    search.addEventListener('input', () => { query = search.value; drawItems(); });
    const items = h('div', { class: 'shortcut-grid' });
    function drawItems() {
      const now = list.filter((s) => (!category || s.category === category)
        && (!query || `${s.title} ${s.target} ${s.category}`.toLowerCase().includes(query.toLowerCase())));
      fill(items, ...now.map((s) => h('div', { class: `shortcut${s.missing ? ' missing' : ''}` },
        h('button', { type: 'button', class: 'shortcut-main', title: s.missing ? `Not found: ${s.target}` : `Open ${s.target}`, disabled: s.missing ? true : null, onclick: () => open(s) },
          icon(KIND_ICON[s.kind]), h('span', { class: 'clip' }, s.title), s.pinned && icon('push_pin', true)),
        h('div', { class: 'row shortcut-tools' },
          s.category && h('span', { class: 'chip soft' }, s.category),
          h('button', { class: 'btn ghost icon-only', 'aria-label': `Move ${s.title} up`, title: 'Move up', onclick: () => move(s, -1) }, icon('arrow_upward')),
          h('button', { class: 'btn ghost icon-only', 'aria-label': `Move ${s.title} down`, title: 'Move down', onclick: () => move(s, 1) }, icon('arrow_downward')),
          h('button', { class: 'btn ghost icon-only', 'aria-label': `Edit ${s.title}`, title: 'Edit', onclick: () => edit(s) }, icon('edit'))))));
      if (!now.length) fill(items, h('p', { class: 'soft' }, list.length ? 'No shortcut matches.' : empty));
    }
    fill(box,
      h('div', { class: 'row' },
        kinds.map(([kind, label]) => h('button', { class: 'btn small', onclick: () => add(kind) }, icon('add'), label)),
        h('span', { class: 'grow' }),
        searchable && list.length > 4 && search,
        categories.length > 0 && select([['', 'All categories'], ...categories.map((c) => [c, c])], category,
          { 'aria-label': 'Category', onchange: (e) => { category = e.target.value; draw(); } })),
      items, openHint && h('p', { class: 'mono faint' }, openHint));
    drawItems();
  }
  load();
  return box;
}

export const APP_NAMES = { tempestplayer: 'TempestPlayer', tempestdl: 'TempestDL', tempestread: 'TempestRead', tempestedit: 'TempestEdit', tempestwatch: 'TempestWatch' };
export const ITEM_ICON = { track: 'music_note', video: 'movie', episode: 'live_tv', title: 'live_tv', book: 'auto_stories', download: 'download', file: 'description' };

/** What one Tempest app shares about its recent activity, with an honest note when there is nothing. */
export function sharedActivity(shared, settings, { title, symbol, limit = 8 } = {}) {
  const name = APP_NAMES[shared.app];
  let note = null;
  if (!shared.enabled) note = `Showing ${name}’s activity is switched off in Settings → Integrations.`;
  else if (!shared.installed && !shared.shared) note = `${name} is not installed. Its activity appears here when it is installed and shares it.`;
  else if (!shared.shared) note = `${name} does not share its recent activity yet. TempestHome reads it once ${name} offers it; nothing else of ${name} is opened.`;
  else if (!shared.items.length) note = `${name} has nothing to show yet.`;
  return h('section', { class: 'card' },
    h('div', { class: 'card-head' }, h('h2', {}, icon(symbol), title ?? name),
      shared.installed && h('button', { class: 'btn small', onclick: () => attempt(async () => { await call('app_launch', { app: shared.app }); toast(`${name} is starting.`); }) }, `Open ${name}`)),
    note ? h('p', { class: 'soft' }, note) : h('div', { class: 'stack activity' }, shared.items.slice(0, limit).map((item) =>
      h('div', { class: 'activity-row' }, icon(ITEM_ICON[item.kind] ?? 'history'),
        h('div', { class: 'grow-col' }, h('div', { class: 'clip' }, item.title), item.subtitle && h('div', { class: 'soft clip' }, item.subtitle),
          item.progress !== null && progressBar(Math.round(item.progress * 100), `${item.title} progress`)),
        item.at && h('span', { class: 'mono faint' }, shortDate(new Date(item.at), settings, false)),
        item.path && h('button', { class: 'btn ghost icon-only', title: `Open with ${name}`, 'aria-label': `Open ${item.title}`,
          onclick: () => attempt(() => call('activity_open', { app: shared.app, path: item.path })) }, icon('open_in_new'))))));
}
