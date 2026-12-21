// Tasks (spec section 6): views, search, filters, sorting, subtasks, repetition.

import { call } from '../api.js';
import { attempt, h, icon, inputOf, select, toast } from '../dom.js';
import { relativeDay, timeOf, today } from '../format.js';
import { PRIORITIES, emptyNote, priorityChip, priorityName, reminderDialog, taskDialog } from '../planner.js';

const VIEWS = [
  ['all', 'All', 'list'], ['today', 'Today', 'today'], ['upcoming', 'Upcoming', 'event_upcoming'],
  ['overdue', 'Overdue', 'running_with_errors'], ['completed', 'Completed', 'task_alt'],
  ['priority', 'By priority', 'flag'], ['category', 'By category', 'category'],
];
const SORTS = [['due', 'Due date'], ['priority', 'Priority'], ['created', 'Newest'], ['title', 'Title']];

export async function tasks(view) {
  let state = await call('planner');
  if (!view.current()) return null;
  const settings = view.app.boot.settings;
  const ui = { view: 'all', search: '', category: '', tag: '', sort: 'due', open: new Set() };

  view.header('Tasks', 'Priorities, due dates, subtasks and repeating tasks',
    h('a', { class: 'btn', href: '#/calendar' }, icon('calendar_month'), 'Calendar'),
    h('button', { class: 'btn primary', onclick: () => edit({}) }, icon('add'), 'New task'));

  const side = h('div', { class: 'card low side-list' });
  const bar = h('div', { class: 'row filters' });
  const list = h('div', { class: 'stack' });
  view.add(h('div', { class: 'split' }, side, h('div', { class: 'stack grow-col' }, bar, list)));

  async function edit(task) {
    const next = await taskDialog(state, task);
    if (next) { state = next; draw(); toast(task.id ? 'Task saved.' : 'Task added.'); }
  }

  async function change(work) {
    const next = await attempt(work);
    if (next) { state = next; draw(); }
  }

  const tops = () => state.tasks.filter((t) => !t.parent_id);
  const subsOf = (id) => state.tasks.filter((t) => t.parent_id === id);
  const t0 = () => today();
  const isOverdue = (t) => !t.done && t.due_date && t.due_date < t0();

  function matches(t) {
    if (ui.category && t.category !== ui.category) return false;
    if (ui.tag && !t.tags.includes(ui.tag)) return false;
    if (ui.search) {
      const q = ui.search.toLowerCase();
      const hay = [t.title, t.notes, t.category, ...t.tags, ...subsOf(t.id).map((s) => s.title)].join(' ').toLowerCase();
      if (!hay.includes(q)) return false;
    }
    switch (ui.view) {
      case 'today': return !t.done && t.due_date && t.due_date <= t0();
      case 'upcoming': return !t.done && t.due_date && t.due_date > t0();
      case 'overdue': return isOverdue(t);
      case 'completed': return t.done;
      default: return !t.done;
    }
  }

  function sorted(items) {
    const by = {
      due: (a, b) => (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999') || (a.due_time ?? '99').localeCompare(b.due_time ?? '99') || b.priority - a.priority,
      priority: (a, b) => b.priority - a.priority || (a.due_date ?? '9999').localeCompare(b.due_date ?? '9999'),
      created: (a, b) => b.created_at.localeCompare(a.created_at),
      title: (a, b) => a.title.localeCompare(b.title),
    }[ui.sort];
    const out = [...items].sort(by);
    if (ui.view === 'completed') out.sort((a, b) => (b.done_at ?? '').localeCompare(a.done_at ?? ''));
    return out;
  }

  function row(t) {
    const subs = subsOf(t.id);
    const doneSubs = subs.filter((s) => s.done).length;
    const open = ui.open.has(t.id);
    const due = t.due_date && h('span', { class: `chip ${isOverdue(t) ? 'bad' : t.due_date === t0() ? 'accent' : 'soft'}` },
      icon('schedule'), relativeDay(t.due_date, settings), t.due_time && ` ${timeOf(`${t.due_date}T${t.due_time}`, settings)}`);
    const body = h('div', { class: 'task-main' },
      h('button', { type: 'button', class: 'task-title', onclick: () => edit(t) }, t.title),
      h('div', { class: 'row' }, priorityChip(t.priority), due,
        t.repeat && h('span', { class: 'chip soft', title: t.repeat }, icon('repeat'), t.repeat),
        t.category && h('span', { class: 'chip soft' }, t.category),
        t.tags.map((tag) => h('button', { type: 'button', class: 'chip tag', onclick: () => { ui.tag = tag; draw(); } }, `#${tag}`)),
        subs.length > 0 && h('button', { type: 'button', class: 'chip soft', 'aria-expanded': String(open),
          onclick: () => { open ? ui.open.delete(t.id) : ui.open.add(t.id); draw(); } }, icon(open ? 'expand_less' : 'expand_more'), `${doneSubs}/${subs.length} subtasks`)),
      t.notes && h('p', { class: 'soft clamp' }, t.notes));
    const actions = h('div', { class: 'row task-actions' },
      !t.done && h('button', { class: 'btn ghost icon-only', title: 'Add subtask', 'aria-label': `Add a subtask to ${t.title}`,
        onclick: async () => { ui.open.add(t.id); await edit({ parent_id: t.id, priority: 0, category: t.category }); } }, icon('playlist_add')),
      !t.done && h('button', { class: 'btn ghost icon-only', title: 'Remind me', 'aria-label': `Add a reminder for ${t.title}`,
        onclick: async () => {
          const next = await reminderDialog(state, { title: t.title, at: t.due_date ? `${t.due_date}T${t.due_time ?? '09:00'}` : undefined }, { kind: 'task', id: t.id });
          if (next) { state = next; draw(); toast('Reminder added.'); }
        } }, icon('notification_add')),
      h('button', { class: 'btn ghost icon-only', title: 'Edit', 'aria-label': `Edit ${t.title}`, onclick: () => edit(t) }, icon('edit')));
    const item = h('div', { class: `task${t.done ? ' done' : ''}` }, check(t), body, actions);
    if (!open || !subs.length) return item;
    return h('div', { class: 'task-group' }, item, h('div', { class: 'subtasks' }, subs.map((s) => h('div', { class: `task sub${s.done ? ' done' : ''}` },
      check(s), h('div', { class: 'task-main' }, h('button', { type: 'button', class: 'task-title', onclick: () => edit(s) }, s.title),
        h('div', { class: 'row' }, priorityChip(s.priority))),
      h('div', { class: 'row task-actions' }, h('button', { class: 'btn ghost icon-only', title: 'Edit', 'aria-label': `Edit ${s.title}`, onclick: () => edit(s) }, icon('edit')))))));
  }

  function check(t) {
    return h('button', { type: 'button', class: 'check', role: 'checkbox', 'aria-checked': String(t.done), 'aria-label': `${t.done ? 'Reopen' : 'Finish'} ${t.title}`,
      onclick: () => change(async () => {
        const next = await call('task_done', { task: t.id, done: !t.done });
        if (!t.done && t.recurrence) toast('Done. The next repetition is ready.');
        return next;
      }) }, icon(t.done ? 'check_circle' : 'radio_button_unchecked', t.done));
  }

  function groups(items) {
    if (ui.view === 'priority') {
      return PRIORITIES.map(([p]) => [priorityName(p), items.filter((t) => t.priority === p)]);
    }
    if (ui.view === 'category') {
      const names = [...new Set(items.map((t) => t.category))].sort((a, b) => (a || '~').localeCompare(b || '~'));
      return names.map((c) => [c || 'No category', items.filter((t) => t.category === c)]);
    }
    if (ui.view === 'all') {
      return [['Overdue', items.filter(isOverdue)], ['Today', items.filter((t) => t.due_date === t0())],
        ['Later', items.filter((t) => t.due_date && t.due_date > t0())], ['No date', items.filter((t) => !t.due_date)]];
    }
    return [[null, items]];
  }

  function count(id) {
    const saved = ui.view;
    ui.view = id;
    const n = tops().filter(matches).length;
    ui.view = saved;
    return n;
  }

  function draw() {
    side.replaceChildren(
      h('nav', { class: 'stack side-nav', 'aria-label': 'Task views' }, VIEWS.map(([id, label, sym]) =>
        h('button', { type: 'button', 'aria-current': ui.view === id ? 'page' : null, onclick: () => { ui.view = id; draw(); } },
          icon(sym), h('span', { class: 'grow' }, label), h('span', { class: 'mono faint' }, String(count(id)))))));

    const search = inputOf('search', ui.search, { placeholder: 'Search tasks', 'aria-label': 'Search tasks', class: 'grow' });
    search.addEventListener('input', () => { ui.search = search.value; drawList(); });
    bar.replaceChildren(search,
      select([['', 'All categories'], ...state.categories.map((c) => [c, c])], ui.category,
        { 'aria-label': 'Category', onchange: (e) => { ui.category = e.target.value; draw(); } }),
      select([['', 'All tags'], ...state.tags.map((t) => [t, `#${t}`])], ui.tag,
        { 'aria-label': 'Tag', onchange: (e) => { ui.tag = e.target.value; draw(); } }),
      select(SORTS, ui.sort, { 'aria-label': 'Sort by', onchange: (e) => { ui.sort = e.target.value; drawList(); } }));
    drawList();
  }

  function drawList() {
    const items = sorted(tops().filter(matches));
    if (!items.length) {
      const text = state.tasks.length === 0 ? 'No tasks yet. Add the first one, with a due date and priority if you like.'
        : ui.search || ui.category || ui.tag ? 'No task matches the search and filters.' : 'Nothing here.';
      list.replaceChildren(emptyNote(text, state.tasks.length === 0 && h('button', { class: 'btn primary', onclick: () => edit({}) }, icon('add'), 'New task')));
      return;
    }
    list.replaceChildren(...groups(items).filter(([, g]) => g.length).map(([name, g]) =>
      h('section', { class: 'card task-list' }, name && h('h3', { class: 'group-head' }, name, h('span', { class: 'mono faint' }, String(g.length))), g.map(row))));
  }

  draw();
  return null;
}
