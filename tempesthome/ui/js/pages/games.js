// Games (spec section 9): personal library, statuses, ratings, playtime, collections, starting games.

import { call } from '../api.js';
import { attempt, confirmDialog, field, fill, formDialog, h, icon, inputOf, select, textArea, toast } from '../dom.js';
import { confirmProgram, cover, hours, ratingPicker, stars } from '../library.js';

const STATUS = [['playing', 'Playing', 'sports_esports'], ['backlog', 'Backlog', 'inventory_2'], ['wishlist', 'Wishlist', 'favorite'],
  ['on_hold', 'On hold', 'pause_circle'], ['completed', 'Completed', 'emoji_events'], ['dropped', 'Dropped', 'block']];
const statusName = (s) => STATUS.find(([k]) => k === s)[1];
const SORTS = [['title', 'Title'], ['recent', 'Recently changed'], ['rating', 'Rating'], ['time', 'Playtime']];

export async function games(view) {
  let state = await call('games');
  if (!view.current()) return null;
  const ui = { status: '', search: '', collection: '', platform: '', sort: 'title' };

  view.header('Games', 'Your game library, backlog and playtime',
    h('button', { class: 'btn primary', onclick: () => edit({ status: 'backlog' }) }, icon('add'), 'Add game'));
  const stats = h('div', { class: 'stat-row' });
  const bar = h('div', { class: 'row filters' });
  const grid = h('div', {});
  view.add(stats, bar, grid);

  async function update(work, message) {
    const next = await attempt(work);
    if (next) { state = next; draw(); if (message) toast(message); }
    return next;
  }

  async function launch(g) {
    let answer = await attempt(() => call('game_launch', { game: g.id }));
    if (answer?.confirm) {
      if (!await confirmProgram(answer.program)) return;
      answer = await attempt(() => call('game_launch', { game: g.id, trust: true }));
    }
    if (answer) { state = answer; draw(); toast(`${g.title} is starting.`); }
  }

  async function addTime(g) {
    const hrs = inputOf('number', '', { min: 0, max: 100, step: 0.25, placeholder: 'e.g. 1.5' });
    const next = await formDialog({ title: `Record playtime: ${g.title}`, confirm: 'Add', body: [field('Hours played', hrs, `Total so far: ${hours(g.minutes)}`)],
      submit: () => call('game_time', { game: g.id, minutes: Math.round(Number(hrs.value) * 60) }) });
    if (next) { state = next; draw(); toast('Playtime recorded.'); }
  }

  async function edit(g) {
    const isNew = !g.id;
    const title = inputOf('text', g.title, { maxlength: 200, required: true, placeholder: 'Game title' });
    const platform = inputOf('text', g.platform, { maxlength: 60, list: 'game-platforms', placeholder: 'e.g. PC, Switch' });
    const status = select(STATUS.map(([k, n]) => [k, n]), g.status, { 'aria-label': 'Status' });
    const rating = ratingPicker(g.rating);
    const time = inputOf('number', g.minutes ? (g.minutes / 60).toFixed(1) : '', { min: 0, step: 0.5, placeholder: '0' });
    const started = inputOf('date', g.started);
    const finished = inputOf('date', g.finished);
    const collections = inputOf('text', (g.collections || []).join(', '), { list: 'game-collections', placeholder: 'comma, separated' });
    const notes = textArea(g.notes, { maxlength: 5000 });
    const extra = isNew ? [] : [
      { label: g.cover ? 'Change cover' : 'Add cover', icon: 'image', run: () => call('game_cover', { game: g.id }) },
      g.cover && { label: 'Remove cover', icon: 'hide_image', run: () => call('game_cover', { game: g.id, remove: true }) },
      { label: g.program ? 'Change program' : 'Choose program', icon: 'terminal', run: () => call('game_program', { game: g.id }) },
      { label: 'Delete', icon: 'delete', danger: true, run: async () => {
        if (!await confirmDialog({ title: `Delete “${g.title}”?`, body: h('p', { class: 'soft' }, 'The game is removed from your library. Its files are not touched.'), confirm: 'Delete', danger: true })) return undefined;
        return call('game_delete', { game: g.id });
      } }].filter(Boolean);
    const next = await formDialog({
      title: isNew ? 'Add game' : 'Edit game', confirm: isNew ? 'Add' : 'Save', wide: true, extra,
      body: [field('Title', title),
        h('div', { class: 'grid form-two' }, field('Platform', platform), field('Status', status)),
        h('div', { class: 'grid form-two' }, field('Rating', rating), field('Playtime (hours)', time)),
        h('div', { class: 'grid form-two' }, field('Started', started), field('Finished', finished)),
        field('Collections', collections), field('Notes', notes),
        !isNew && h('p', { class: 'mono faint' }, g.program ? `Program: ${g.program}` : 'No program chosen. Choose the game’s .exe or shortcut to start it from here.'),
        h('datalist', { id: 'game-platforms' }, state.platforms.map((p) => h('option', { value: p }))),
        h('datalist', { id: 'game-collections' }, state.collections.map((c) => h('option', { value: c })))],
      submit: () => call('game_save', { game: { id: g.id, title: title.value, platform: platform.value, status: status.value,
        rating: rating.value ? Number(rating.value) : null, minutes: Math.round(Number(time.value || 0) * 60),
        started: started.value || null, finished: finished.value || null, collections: collections.value, notes: notes.value } }),
    });
    if (next) { state = next; draw(); }
  }

  function card(g) {
    return h('article', { class: 'lib-card' },
      h('button', { type: 'button', class: 'lib-cover', onclick: () => edit(g), 'aria-label': `Edit ${g.title}` }, cover(g.cover, 'sports_esports', g.title)),
      h('div', { class: 'lib-body' },
        h('button', { type: 'button', class: 'task-title clip', onclick: () => edit(g), title: g.title }, g.title),
        h('div', { class: 'row' }, h('span', { class: `chip ${g.status === 'playing' ? 'accent' : 'soft'}` }, statusName(g.status)),
          g.platform && h('span', { class: 'mono soft' }, g.platform)),
        h('div', { class: 'spread' }, stars(g.rating) ?? h('span', { class: 'mono faint' }, 'Not rated'), h('span', { class: 'mono soft' }, hours(g.minutes))),
        h('div', { class: 'row' },
          g.program && h('button', { class: 'btn primary small', onclick: () => launch(g) }, icon('play_arrow'), 'Start'),
          h('button', { class: 'btn small', onclick: () => addTime(g) }, icon('timer'), 'Playtime'))));
  }

  function draw() {
    const st = state.stats;
    fill(stats,
      ...[['Total', st.total, 'stadia_controller'], ['Playing', st.playing, 'sports_esports'], ['Backlog', st.backlog, 'inventory_2'],
        ['Completed', st.completed, 'emoji_events'], ['Playtime', hours(st.minutes), 'timer']].map(([label, value, sym]) =>
        h('div', { class: 'stat' }, icon(sym), h('div', {}, h('strong', {}, String(value)), h('span', { class: 'mono soft' }, label)))));
    const search = inputOf('search', ui.search, { placeholder: 'Search games', 'aria-label': 'Search games', class: 'grow' });
    search.addEventListener('input', () => { ui.search = search.value; drawGrid(); });
    fill(bar,
      h('div', { class: 'segmented', role: 'group', 'aria-label': 'Status' },
        [['', 'All'], ...STATUS.map(([k, n]) => [k, n])].map(([k, n]) => h('button', { type: 'button', 'aria-pressed': String(ui.status === k),
          onclick: () => { ui.status = k; draw(); } }, n, k && st[k] ? h('span', { class: 'mono' }, ` ${st[k]}`) : ''))),
      search,
      state.platforms.length > 0 && select([['', 'All platforms'], ...state.platforms.map((p) => [p, p])], ui.platform, { 'aria-label': 'Platform', onchange: (e) => { ui.platform = e.target.value; drawGrid(); } }),
      state.collections.length > 0 && select([['', 'All collections'], ...state.collections.map((c) => [c, c])], ui.collection, { 'aria-label': 'Collection', onchange: (e) => { ui.collection = e.target.value; drawGrid(); } }),
      select(SORTS, ui.sort, { 'aria-label': 'Sort by', onchange: (e) => { ui.sort = e.target.value; drawGrid(); } }));
    drawGrid();
  }

  function drawGrid() {
    const q = ui.search.toLowerCase();
    const shown = state.games.filter((g) => (!ui.status || g.status === ui.status) && (!ui.platform || g.platform === ui.platform)
      && (!ui.collection || g.collections.includes(ui.collection))
      && (!q || [g.title, g.platform, g.notes, ...g.collections].join(' ').toLowerCase().includes(q)));
    const by = { title: (a, b) => a.title.localeCompare(b.title), recent: (a, b) => b.updated_at.localeCompare(a.updated_at),
      rating: (a, b) => (b.rating ?? 0) - (a.rating ?? 0), time: (a, b) => b.minutes - a.minutes }[ui.sort];
    shown.sort(by);
    fill(grid, shown.length ? h('div', { class: 'lib-grid' }, shown.map(card))
      : h('div', { class: 'muted-box soft empty' }, h('p', {}, state.games.length ? 'No game matches.' : 'Your library is empty. Add the games you play, finished or want to play.'),
        !state.games.length && h('button', { class: 'btn primary', onclick: () => edit({ status: 'backlog' }) }, icon('add'), 'Add game')));
  }

  draw();
  return null;
}
