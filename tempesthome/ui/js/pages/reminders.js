// Reminders (spec section 8): due, upcoming and done reminders, snoozing, and notification settings.

import { call } from '../api.js';
import { attempt, h, icon, segmented, switchButton, toast } from '../dom.js';
import { isoMoment, relativeDay, timeOf } from '../format.js';
import { emptyNote, linkName, priorityChip, reminderDialog } from '../planner.js';

export async function reminders(view) {
  const { boot } = view.app;
  let state = await call('planner');
  if (!view.current()) return null;
  let tab = 'open';

  view.header('Reminders', 'Announced by Windows when they are due, while TempestHome runs',
    h('button', { class: 'btn primary', onclick: () => edit({}) }, icon('add'), 'New reminder'));
  const list = h('div', { class: 'stack' });
  const side = h('div', { class: 'stack cal-side' });
  view.add(h('div', { class: 'split cal' }, h('div', { class: 'stack grow-col' }, list), side));

  async function edit(r) {
    const next = await reminderDialog(state, r);
    if (next) { state = next; draw(); toast(r.id ? 'Reminder saved.' : 'Reminder added.'); }
  }

  async function change(work, message) {
    const next = await attempt(work);
    if (next) { state = next; draw(); if (message) toast(message); }
  }

  function row(r) {
    const due = r.due;
    const late = !r.done && due <= isoMoment(new Date());
    const linked = linkName(state, r);
    return h('div', { class: `task${r.done ? ' done' : ''}${late ? ' late' : ''}` },
      h('button', { type: 'button', class: 'check', role: 'checkbox', 'aria-checked': String(r.done), 'aria-label': `${r.done ? 'Reopen' : 'Done'}: ${r.title}`,
        onclick: () => change(() => call(r.done ? 'reminder_reopen' : 'reminder_done', { reminder: r.id }),
          !r.done && r.recurrence ? 'Done. It comes back at its next time.' : null) },
      icon(r.done ? 'check_circle' : 'notifications', r.done)),
      h('div', { class: 'task-main' },
        h('button', { type: 'button', class: 'task-title', onclick: () => edit(r) }, r.title),
        h('div', { class: 'row' },
          h('span', { class: `chip ${late ? 'bad' : 'soft'}` }, icon(r.snoozed ? 'snooze' : 'schedule'),
            `${relativeDay(due.slice(0, 10), boot.settings)} ${timeOf(due, boot.settings)}`, r.snoozed && ' (snoozed)'),
          priorityChip(r.priority),
          r.repeat && h('span', { class: 'chip soft' }, icon('repeat'), r.repeat),
          r.category && h('span', { class: 'chip soft' }, r.category),
          linked && h('a', { class: 'chip soft', href: r.link_kind === 'task' ? '#/tasks' : '#/calendar' }, icon(r.link_kind === 'task' ? 'task_alt' : 'event'), linked)),
        r.notes && h('p', { class: 'soft clamp' }, r.notes)),
      h('div', { class: 'row task-actions' },
        !r.done && [['10 min', 10], ['1 h', 60], ['Tomorrow', 24 * 60]].map(([label, minutes]) =>
          h('button', { class: 'btn ghost small', title: `Snooze ${label}`, onclick: () => change(() => call('reminder_snooze', { reminder: r.id, minutes }), `Snoozed for ${label}.`) },
            icon('snooze'), label)),
        h('button', { class: 'btn ghost icon-only', title: 'Edit', 'aria-label': `Edit ${r.title}`, onclick: () => edit(r) }, icon('edit'))));
  }

  function drawList() {
    const now = isoMoment(new Date());
    const open = state.reminders.filter((r) => !r.done);
    const due = open.filter((r) => r.due <= now);
    const later = open.filter((r) => r.due > now);
    const done = state.reminders.filter((r) => r.done);
    const tabs = segmented([['open', `Open (${open.length})`], ['done', `Done (${done.length})`]], tab, (v) => { tab = v; drawList(); }, 'Show');
    const parts = tab === 'open'
      ? [due.length > 0 && h('section', { class: 'card task-list' }, h('h3', { class: 'group-head bad' }, 'Due now', h('span', { class: 'mono' }, String(due.length))), due.map(row)),
        later.length > 0 && h('section', { class: 'card task-list' }, h('h3', { class: 'group-head' }, 'Upcoming', h('span', { class: 'mono faint' }, String(later.length))), later.map(row)),
        !open.length && emptyNote('No open reminders.', h('button', { class: 'btn primary', onclick: () => edit({}) }, icon('add'), 'New reminder'))]
      : [done.length ? h('section', { class: 'card task-list' }, done.map(row)) : emptyNote('No finished reminders yet.')];
    list.replaceChildren(h('div', { class: 'spread' }, tabs), ...parts.filter(Boolean));
  }

  async function set(key, value) {
    const next = await attempt(() => call('set_setting', { key, value }));
    if (next) { boot.settings = next; window.tempestSettings = next; drawSide(); }
  }

  function drawSide() {
    const s = boot.settings;
    const line = (label, control) => h('div', { class: 'spread' }, h('span', {}, label), control);
    side.replaceChildren(h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h2', {}, icon('notifications_active'), 'Notifications')),
      h('div', { class: 'stack' },
        line('Reminders', switchButton(s.notify_reminders, '', (v) => set('notify_reminders', v))),
        line('Tasks with a due time', switchButton(s.notify_tasks, '', (v) => set('notify_tasks', v))),
        line('Appointments', switchButton(s.notify_events, '', (v) => set('notify_events', v))),
        line('Before appointments', h('select', { 'aria-label': 'Minutes before appointments', onchange: (e) => set('event_lead', Number(e.target.value)) },
          [0, 5, 10, 15, 30, 60].map((m) => h('option', { value: m, selected: m === s.event_lead ? true : null }, m ? `${m} min` : 'At the start')))),
        h('p', { class: 'mono faint' }, 'Notifications appear while TempestHome runs, also in the taskbar when the window is closed. If Windows has notifications turned off (Focus or “Do not disturb”), due reminders are still listed here and on the dashboard.'))));
  }

  function draw() { drawList(); drawSide(); }
  draw();
  const tick = setInterval(drawList, 60000);
  return () => clearInterval(tick);
}
