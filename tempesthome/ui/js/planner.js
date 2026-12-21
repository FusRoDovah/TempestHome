// Shared parts of the planner pages: labels and the editors for tasks, appointments and reminders.

import { call } from './api.js';
import { confirmDialog, field, formDialog, h, icon, inputOf, select, suggestions, textArea } from './dom.js';
import { addDays, isoMoment, today } from './format.js';

export const PRIORITIES = [
  [4, 'Urgent', 'bad'], [3, 'High', 'warm'], [2, 'Medium', 'accent'], [1, 'Low', 'soft'], [0, 'No priority', 'faint'],
];
export const priorityName = (p) => PRIORITIES.find(([k]) => k === p)[1];
export const priorityClass = (p) => PRIORITIES.find(([k]) => k === p)[2];

export function priorityChip(p) {
  return p > 0 ? h('span', { class: `chip ${priorityClass(p)}` }, priorityName(p).toUpperCase()) : null;
}

/** Repetition controls. read() gives the rule for the server, or null. */
function repetition(rule) {
  const freq = select([['', 'Does not repeat'], ['daily', 'Daily'], ['weekly', 'Weekly'], ['monthly', 'Monthly'], ['yearly', 'Yearly']],
    rule?.freq ?? '', { 'aria-label': 'Repeat' });
  const every = inputOf('number', rule?.interval ?? 1, { min: 1, max: 999, 'aria-label': 'Every', style: { width: '70px' } });
  const endKind = select([['never', 'forever'], ['until', 'until'], ['count', 'times']],
    rule?.until ? 'until' : rule?.count ? 'count' : 'never', { 'aria-label': 'Ends' });
  const until = inputOf('date', rule?.until ?? '', { 'aria-label': 'Until' });
  const count = inputOf('number', rule?.count ?? 10, { min: 1, max: 9999, 'aria-label': 'Number of times', style: { width: '80px' } });
  const more = h('div', { class: 'row' }, h('span', { class: 'soft' }, 'every'), every, endKind, until, count);
  const sync = () => {
    more.hidden = !freq.value;
    until.hidden = endKind.value !== 'until';
    count.hidden = endKind.value !== 'count';
  };
  freq.addEventListener('change', sync);
  endKind.addEventListener('change', sync);
  sync();
  return {
    node: field('Repeat', h('div', { class: 'stack', style: { gap: '8px' } }, freq, more)),
    read: () => (freq.value ? {
      freq: freq.value, interval: Number(every.value) || 1,
      until: endKind.value === 'until' ? until.value || null : null,
      count: endKind.value === 'count' ? Number(count.value) || null : null,
    } : null),
  };
}

const priorityPicker = (value) => select(PRIORITIES.map(([k, name]) => [k, name]), value ?? 0, { 'aria-label': 'Priority' });

/** Create or edit a task. Resolves with the new planner state, or null. */
export async function taskDialog(state, task = {}) {
  const isNew = !task.id;
  const title = inputOf('text', task.title, { required: true, maxlength: 200, placeholder: 'What needs doing?' });
  const notes = textArea(task.notes, { maxlength: 5000, placeholder: 'Description (optional)' });
  const due = inputOf('date', task.due_date);
  const time = inputOf('time', task.due_time);
  const priority = priorityPicker(task.priority);
  const category = inputOf('text', task.category, { list: 'task-categories', maxlength: 40, placeholder: 'e.g. Finance' });
  const tags = inputOf('text', (task.tags || []).join(', '), { list: 'task-tags', maxlength: 400, placeholder: 'comma, separated' });
  const repeat = repetition(task.recurrence);
  const sub = Boolean(task.parent_id);
  const extra = isNew ? [] : [{ label: 'Delete', icon: 'delete', danger: true, run: async () => {
    if (!await confirmDialog({ title: `Delete “${task.title}”?`, body: h('p', { class: 'soft' }, sub ? 'The subtask is removed.' : 'The task, its subtasks and reminders linked to it are removed.'), confirm: 'Delete', danger: true })) return undefined;
    return call('task_delete', { task: task.id });
  } }];
  return formDialog({
    title: isNew ? (sub ? 'New subtask' : 'New task') : (sub ? 'Edit subtask' : 'Edit task'),
    confirm: isNew ? 'Add' : 'Save',
    wide: true,
    extra,
    body: [
      field('Title', title), field('Description', notes),
      !sub && h('div', { class: 'grid form-two' }, field('Due date', due), field('Due time', time, 'Optional. Tasks with a time can notify you.')),
      h('div', { class: 'grid form-two' }, field('Priority', priority), field('Category', category)),
      field('Tags', tags),
      !sub && repeat.node,
      suggestions('task-categories', state.categories), suggestions('task-tags', state.tags),
    ],
    submit: async () => {
      const r = await call('task_save', { task: {
        id: task.id, parent_id: task.parent_id, title: title.value, notes: notes.value,
        due_date: sub ? null : due.value || null, due_time: sub ? null : time.value || null,
        priority: Number(priority.value), category: category.value, tags: tags.value,
        recurrence: sub ? null : repeat.read(),
      } });
      return r;
    },
  });
}

/** Create or edit an appointment. `day` is the clicked occurrence of a repeating one. */
export async function eventDialog(state, event = {}, day = null) {
  const isNew = !event.id;
  const startDay = day ?? event.start?.slice(0, 10) ?? today();
  // a repeating event is edited as a whole series, starting from its first date
  const base = event.id ? state.events.find((e) => e.id === event.id) ?? event : event;
  const allDay = h('input', { type: 'checkbox', checked: base.all_day ? true : null });
  const title = inputOf('text', base.title, { required: true, maxlength: 200, placeholder: 'Appointment' });
  const s = base.start ?? `${startDay}T09:00`;
  const e = base.end ?? `${startDay}T10:00`;
  const startDate = inputOf('date', s.slice(0, 10));
  const startTime = inputOf('time', s.length > 10 ? s.slice(11, 16) : '09:00');
  const endDate = inputOf('date', e.slice(0, 10));
  const endTime = inputOf('time', e.length > 10 ? e.slice(11, 16) : '10:00');
  const location = inputOf('text', base.location, { maxlength: 200, placeholder: 'Optional' });
  const notes = textArea(base.notes, { maxlength: 5000, placeholder: 'Description (optional)' });
  const category = inputOf('text', base.category, { list: 'event-categories', maxlength: 40 });
  const openTasks = state.tasks.filter((t) => !t.done && !t.parent_id);
  const task = select([['', 'No task'], ...openTasks.map((t) => [t.id, t.title])], base.task_id ?? '', { 'aria-label': 'Linked task' });
  const repeat = repetition(base.recurrence);
  const syncTimes = () => { startTime.hidden = allDay.checked; endTime.hidden = allDay.checked; };
  allDay.addEventListener('change', syncTimes);
  syncTimes();
  // moving the start moves the end with it, keeping the length
  let lastStart = startDate.value;
  startDate.addEventListener('change', () => {
    if (startDate.value && lastStart && endDate.value) {
      const shift = (new Date(startDate.value) - new Date(lastStart)) / 86400000;
      endDate.value = addDays(endDate.value, shift);
    }
    lastStart = startDate.value;
  });

  const extra = [];
  if (!isNew && base.recurrence && day) {
    extra.push({ label: 'Remove this day only', icon: 'event_busy', run: () => call('event_skip', { event: base.id, day }) });
  }
  if (!isNew) {
    extra.push({ label: base.recurrence ? 'Delete series' : 'Delete', icon: 'delete', danger: true, run: async () => {
      if (!await confirmDialog({ title: `Delete “${base.title}”?`, body: h('p', { class: 'soft' }, base.recurrence ? 'Every repetition of this appointment is removed.' : 'The appointment is removed.'), confirm: 'Delete', danger: true })) return undefined;
      return call('event_delete', { event: base.id });
    } });
  }
  return formDialog({
    title: isNew ? 'New appointment' : 'Edit appointment',
    confirm: isNew ? 'Add' : 'Save',
    wide: true,
    extra,
    body: [
      field('Title', title),
      h('label', { class: 'row' }, allDay, 'All day'),
      h('div', { class: 'grid form-two' },
        field('Starts', h('div', { class: 'row' }, startDate, startTime)),
        field('Ends', h('div', { class: 'row' }, endDate, endTime))),
      h('div', { class: 'grid form-two' }, field('Location', location), field('Category', category)),
      field('Description', notes),
      field('Belongs to task', task),
      repeat.node,
      base.recurrence && day && h('p', { class: 'mono faint' }, 'Changes apply to every repetition.'),
      suggestions('event-categories', state.categories),
    ],
    submit: () => call('event_save', { event: {
      id: base.id, title: title.value, all_day: allDay.checked,
      start: allDay.checked ? startDate.value : `${startDate.value}T${startTime.value || '00:00'}`,
      end: allDay.checked ? endDate.value || startDate.value : `${endDate.value || startDate.value}T${endTime.value || '00:00'}`,
      location: location.value, notes: notes.value, category: category.value, task_id: task.value || null,
      recurrence: repeat.read(),
    } }),
  });
}

/** Create or edit a reminder. `link` preselects a task or appointment: { kind, id }. */
export async function reminderDialog(state, reminder = {}, link = null) {
  const isNew = !reminder.id;
  const soon = new Date(Date.now() + 60 * 60 * 1000);
  soon.setMinutes(0);
  const at = reminder.at ?? isoMoment(soon);
  const title = inputOf('text', reminder.title, { required: true, maxlength: 200, placeholder: 'Remind me to…' });
  const notes = textArea(reminder.notes, { maxlength: 2000, placeholder: 'Notes (optional)' });
  const date = inputOf('date', at.slice(0, 10));
  const time = inputOf('time', at.slice(11, 16));
  const priority = priorityPicker(reminder.priority);
  const category = inputOf('text', reminder.category, { list: 'reminder-categories', maxlength: 40 });
  const kind = reminder.link_kind ?? link?.kind ?? '';
  const id = reminder.link_id ?? link?.id ?? '';
  const targets = [['', 'Nothing'],
    ...state.tasks.filter((t) => !t.parent_id && (!t.done || t.id === id)).map((t) => [`task:${t.id}`, `Task: ${t.title}`]),
    ...state.events.map((e) => [`event:${e.id}`, `Appointment: ${e.title}`])];
  const linked = select(targets, kind ? `${kind}:${id}` : '', { 'aria-label': 'Linked to' });
  const repeat = repetition(reminder.recurrence);
  const extra = isNew ? [] : [{ label: 'Delete', icon: 'delete', danger: true, run: async () => {
    if (!await confirmDialog({ title: `Delete “${reminder.title}”?`, confirm: 'Delete', danger: true })) return undefined;
    return call('reminder_delete', { reminder: reminder.id });
  } }];
  return formDialog({
    title: isNew ? 'New reminder' : 'Edit reminder',
    confirm: isNew ? 'Add' : 'Save',
    wide: true,
    extra,
    body: [
      field('Title', title),
      h('div', { class: 'grid form-two' }, field('Date', date), field('Time', time)),
      h('div', { class: 'grid form-two' }, field('Priority', priority), field('Category', category)),
      field('Linked to', linked),
      field('Notes', notes),
      repeat.node,
      suggestions('reminder-categories', state.categories),
    ],
    submit: () => {
      const [lk, lid] = linked.value ? linked.value.split(':') : [null, null];
      return call('reminder_save', { reminder: {
        id: reminder.id, title: title.value, notes: notes.value, at: `${date.value}T${time.value || '09:00'}`,
        priority: Number(priority.value), category: category.value, link_kind: lk, link_id: lid,
        recurrence: repeat.read(),
      } });
    },
  });
}

/** The name of what a reminder is linked to. */
export function linkName(state, r) {
  if (r.link_kind === 'task') return state.tasks.find((t) => t.id === r.link_id)?.title;
  if (r.link_kind === 'event') return state.events.find((e) => e.id === r.link_id)?.title;
  return null;
}

export const emptyNote = (text, button) => h('div', { class: 'muted-box soft empty' }, h('p', {}, text), button);
export { icon };
