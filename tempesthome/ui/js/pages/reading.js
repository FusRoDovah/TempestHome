// Reading (spec section 13): currently reading, planned, completed, lists, progress, goal, statistics.

import { call } from '../api.js';
import { attempt, confirmDialog, field, fill, formDialog, h, icon, inputOf, select, textArea, toast } from '../dom.js';
import { cover, progressBar, ratingPicker, sharedActivity, stars } from '../library.js';

const STATUS = [['reading', 'Currently reading'], ['planned', 'Planned'], ['completed', 'Completed'], ['dropped', 'Dropped']];

export async function reading(view) {
  const { boot } = view.app;
  let state = await call('reading');
  if (!view.current()) return null;
  const ui = { status: 'reading', list: '', search: '' };

  view.header('Reading', 'Reading lists, progress and your yearly goal',
    h('button', { class: 'btn primary', onclick: () => edit({ status: 'planned' }) }, icon('add'), 'Add book'));
  const top = h('div', { class: 'grid two' });
  const bar = h('div', { class: 'row filters' });
  const list = h('div', {});
  view.add(top, bar, list);

  async function edit(b) {
    const isNew = !b.id;
    const title = inputOf('text', b.title, { maxlength: 200, required: true });
    const author = inputOf('text', b.author, { maxlength: 120 });
    const status = select(STATUS, b.status, { 'aria-label': 'Status' });
    const pages = inputOf('number', b.pages, { min: 1, max: 100000 });
    const page = inputOf('number', b.page ?? 0, { min: 0, max: 100000 });
    const rating = ratingPicker(b.rating);
    const started = inputOf('date', b.started);
    const finished = inputOf('date', b.finished);
    const lists = inputOf('text', (b.lists || []).join(', '), { list: 'reading-lists', placeholder: 'e.g. Light novels, Summer' });
    const notes = textArea(b.notes, { maxlength: 10000, rows: 4 });
    const extra = isNew ? [] : [
      { label: b.cover ? 'Change cover' : 'Add cover', icon: 'image', run: () => call('book_cover', { book: b.id }) },
      b.cover && { label: 'Remove cover', icon: 'hide_image', run: () => call('book_cover', { book: b.id, remove: true }) },
      { label: 'Delete', icon: 'delete', danger: true, run: async () => {
        if (!await confirmDialog({ title: `Delete “${b.title}”?`, confirm: 'Delete', danger: true })) return undefined;
        return call('book_delete', { book: b.id });
      } }].filter(Boolean);
    const next = await formDialog({
      title: isNew ? 'Add book' : 'Edit book', confirm: isNew ? 'Add' : 'Save', wide: true, extra,
      body: [h('div', { class: 'grid form-two' }, field('Title', title), field('Author', author)),
        h('div', { class: 'grid form-two' }, field('Status', status), field('Rating', rating)),
        h('div', { class: 'grid form-two' }, field('Pages', pages), field('Current page', page)),
        h('div', { class: 'grid form-two' }, field('Started', started), field('Finished', finished)),
        field('Reading lists', lists), field('Notes', notes),
        h('datalist', { id: 'reading-lists' }, state.lists.map((l) => h('option', { value: l })))],
      submit: () => call('book_save', { book: { id: b.id, title: title.value, author: author.value, status: status.value,
        pages: pages.value ? Number(pages.value) : null, page: Number(page.value || 0), rating: rating.value ? Number(rating.value) : null,
        started: started.value || null, finished: finished.value || null, lists: lists.value, notes: notes.value } }),
    });
    if (next) { state = next; draw(); }
  }

  async function setPage(b) {
    const page = inputOf('number', b.page, { min: 0, max: b.pages ?? 100000 });
    const next = await formDialog({ title: `Progress: ${b.title}`, confirm: 'Save',
      body: [field('Current page', page, b.pages ? `of ${b.pages}. The last page finishes the book.` : 'Add the number of pages to see the progress.')],
      submit: () => call('book_progress', { book: b.id, page: Number(page.value || 0) }) });
    if (next) {
      const done = next.books.find((x) => x.id === b.id)?.status === 'completed' && b.status !== 'completed';
      state = next; draw(); toast(done ? `Finished “${b.title}”.` : 'Progress saved.');
    }
  }

  async function goal() {
    const value = inputOf('number', state.goal, { min: 0, max: 1000 });
    const next = await formDialog({ title: `Reading goal ${state.year}`, confirm: 'Save',
      body: [field('Books this year', value, '0 means no goal.')],
      submit: () => call('set_setting', { key: 'reading_goal', value: Number(value.value || 0) }) });
    if (next) { boot.settings = next; state = await call('reading'); draw(); }
  }

  function row(b) {
    return h('article', { class: 'book' },
      h('button', { type: 'button', class: 'lib-cover small', onclick: () => edit(b), 'aria-label': `Edit ${b.title}` }, cover(b.cover, 'menu_book', b.title)),
      h('div', { class: 'grow-col stack', style: { gap: '6px' } },
        h('div', { class: 'spread' }, h('button', { type: 'button', class: 'task-title clip', onclick: () => edit(b) }, b.title), stars(b.rating)),
        h('div', { class: 'row' }, b.author && h('span', { class: 'soft' }, b.author), b.lists.map((l) => h('span', { class: 'chip soft' }, l))),
        b.progress !== null && h('div', { class: 'row' }, h('div', { class: 'grow' }, progressBar(b.progress, `${b.title} progress`)),
          h('span', { class: 'mono soft' }, b.pages ? `${b.page} / ${b.pages} · ${b.progress}%` : `${b.progress}%`))),
      h('div', { class: 'row task-actions' },
        b.status !== 'completed' && h('button', { class: 'btn small', onclick: () => setPage(b) }, icon('bookmark'), 'Progress'),
        h('button', { class: 'btn ghost icon-only', 'aria-label': `Edit ${b.title}`, title: 'Edit', onclick: () => edit(b) }, icon('edit'))));
  }

  function draw() {
    const st = state.stats;
    const pct = state.goal ? Math.round(100 * st.finished / state.goal) : null;
    fill(top,
      h('section', { class: 'card' },
        h('div', { class: 'card-head' }, h('h2', {}, icon('flag'), `Goal ${state.year}`), h('button', { class: 'btn small', onclick: goal }, 'Change')),
        state.goal
          ? h('div', { class: 'stack' }, h('div', { class: 'spread' }, h('strong', { class: 'big' }, `${st.finished} / ${state.goal} books`), h('span', { class: 'mono soft' }, `${pct}%`)),
            progressBar(pct, 'Reading goal'))
          : h('p', { class: 'soft' }, 'No goal set.'),
        h('div', { class: 'stat-row compact', style: { marginTop: '14px' } },
          [['Reading', st.reading], ['Planned', st.planned], [`Pages in ${state.year}`, st.pages], ['Average', st.rating ? `${st.rating} ★` : '–']].map(([l, v]) =>
            h('div', { class: 'stat' }, h('div', {}, h('strong', {}, String(v)), h('span', { class: 'mono soft' }, l)))))),
      sharedActivity(state.tempestread, boot.settings, { title: 'TempestRead', symbol: 'auto_stories', limit: 5 }));
    const search = inputOf('search', ui.search, { placeholder: 'Search books', 'aria-label': 'Search books', class: 'grow' });
    search.addEventListener('input', () => { ui.search = search.value; drawList(); });
    fill(bar,
      h('div', { class: 'segmented', role: 'group', 'aria-label': 'Status' }, [...STATUS, ['', 'All']].map(([k, n]) =>
        h('button', { type: 'button', 'aria-pressed': String(ui.status === k), onclick: () => { ui.status = k; draw(); } }, n))),
      search,
      state.lists.length > 0 && select([['', 'All reading lists'], ...state.lists.map((l) => [l, l])], ui.list, { 'aria-label': 'Reading list', onchange: (e) => { ui.list = e.target.value; drawList(); } }));
    drawList();
  }

  function drawList() {
    const q = ui.search.toLowerCase();
    const shown = state.books.filter((b) => (!ui.status || b.status === ui.status) && (!ui.list || b.lists.includes(ui.list))
      && (!q || [b.title, b.author, b.notes, ...b.lists].join(' ').toLowerCase().includes(q)));
    fill(list, shown.length ? h('section', { class: 'card task-list' }, shown.map(row))
      : h('div', { class: 'muted-box soft empty' }, h('p', {}, state.books.length ? 'No book here.' : 'No books yet. Add what you read or want to read.'),
        !state.books.length && h('button', { class: 'btn primary', onclick: () => edit({ status: 'planned' }) }, icon('add'), 'Add book')));
  }

  draw();
  return null;
}
