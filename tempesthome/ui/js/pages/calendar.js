// Calendar (spec section 7): month, week, day and agenda views, appointments, task deadlines, and
// the releases TempestTrack shares (spec section 17), which a switch shows or hides.

import { call } from '../api.js';
import { attempt, fill, h, icon, segmented, toast } from '../dom.js';
import { addDays, formatDate, isoDay, parseLocal, relativeDay, shortDate, timeOf, today } from '../format.js';
import { emptyNote, eventDialog, priorityChip, taskDialog } from '../planner.js';

const VIEWS = [['month', 'Month'], ['week', 'Week'], ['day', 'Day'], ['agenda', 'Agenda']];
const AGENDA_DAYS = 60;

const RELEASE_ICON = { episode: 'live_tv', chapter: 'menu_book', film: 'movie', title: 'live_tv' };

export async function calendar(view) {
  let settings = view.app.boot.settings;
  const ui = { view: 'month', day: today() };
  let state = await call('planner');
  let items = [];
  let releases = { integration: true, shared: false, items: [] };
  if (!view.current()) return null;

  const head = h('div', { class: 'spread cal-head' });
  const body = h('div', {});
  const side = h('div', { class: 'stack cal-side' });
  view.add(h('div', { class: 'split cal' }, h('section', { class: 'card grow-col' }, head, body), side));

  function weekStart(day) {
    const d = parseLocal(day);
    const offset = settings.week_start === 'sunday' ? d.getDay() : (d.getDay() + 6) % 7;
    return addDays(day, -offset);
  }

  function range() {
    if (ui.view === 'month') {
      const first = `${ui.day.slice(0, 7)}-01`;
      const start = weekStart(first);
      return [start, addDays(start, 41)];
    }
    if (ui.view === 'week') { const s = weekStart(ui.day); return [s, addDays(s, 6)]; }
    if (ui.view === 'day') return [ui.day, ui.day];
    return [ui.day, addDays(ui.day, AGENDA_DAYS - 1)];
  }

  async function load() {
    const [first, last] = range();
    const [got, rel] = await Promise.all([attempt(() => call('calendar', { first, last })),
      call('calendar_releases', { first, last }).catch(() => null)]);
    if (rel) releases = rel;
    if (got && view.current()) { items = got; draw(); }
  }

  async function refreshAll(next) {
    if (next) { state = next; await load(); }
  }

  const deadlines = (day) => state.tasks.filter((t) => !t.parent_id && !t.done && t.due_date === day);
  const eventsOn = (day) => items.filter((e) => e.start.slice(0, 10) <= day && e.end.slice(0, 10) >= day);
  const releasesOn = (day) => (settings.calendar_releases ? releases.items.filter((r) => r.day === day) : []);

  async function showReleases(on) {
    const next = await attempt(() => call('set_setting', { key: 'calendar_releases', value: on }));
    if (!next) return;
    view.app.boot.settings = next; window.tempestSettings = next; settings = next;
    await load();
    if (on && !releases.shared) toast(releases.integration ? 'TempestTrack has not shared any releases yet. Start TempestTrack once, with “Share with TempestHome” switched on in its settings.'
      : 'The TempestTrack integration is switched off in Settings → Integrations.', true);
  }

  function title() {
    const d = parseLocal(ui.day);
    if (ui.view === 'month') return d.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
    if (ui.view === 'day') return formatDate(d, settings);
    const [a, b] = range();
    return `${shortDate(a, settings, false)} – ${shortDate(b, settings, false)} ${parseLocal(b).getFullYear()}`;
  }

  function step(n) {
    if (ui.view === 'month') {
      const d = parseLocal(`${ui.day.slice(0, 7)}-01`);
      d.setMonth(d.getMonth() + n);
      ui.day = isoDay(d);
    } else {
      ui.day = addDays(ui.day, n * ({ week: 7, day: 1, agenda: AGENDA_DAYS }[ui.view]));
    }
    load();
  }

  async function openEvent(e) {
    const next = await eventDialog(state, e, e.recurring ? e.day : null);
    if (next) { await refreshAll(next); toast('Calendar saved.'); }
  }

  async function newEvent(day) {
    const next = await eventDialog(state, { start: `${day}T09:00`, end: `${day}T10:00` });
    if (next) { await refreshAll(next); toast('Appointment added.'); }
  }

  async function openTask(t) {
    const next = await taskDialog(state, t);
    if (next) await refreshAll(next);
  }

  function eventChip(e, day, compact = true) {
    const time = e.all_day ? null : e.start.slice(0, 10) === day ? timeOf(e.start, settings) : '…';
    return h('button', { type: 'button', class: `cal-item${e.all_day ? ' all-day' : ''}`, title: [e.title, e.location, e.repeat].filter(Boolean).join(' · '),
      onclick: (ev) => { ev.stopPropagation(); openEvent(e); } },
    time && h('span', { class: 'mono' }, time), h('span', { class: 'clip' }, e.title),
    !compact && e.location && h('span', { class: 'soft clip' }, ` · ${e.location}`),
    e.recurring && icon('repeat'));
  }

  function taskChip(t, compact = true) {
    return h('button', { type: 'button', class: 'cal-item task-due', title: `Task due: ${t.title}`, onclick: (ev) => { ev.stopPropagation(); openTask(t); } },
      icon('task_alt'), t.due_time && h('span', { class: 'mono' }, timeOf(`${t.due_date}T${t.due_time}`, settings)),
      h('span', { class: 'clip' }, t.title), !compact && priorityChip(t.priority));
  }

  function releaseChip(r, compact = true) {
    const what = `${r.title}${r.subtitle ? ` · ${r.subtitle}` : ''}`;
    return h('div', { class: 'cal-item release', title: `Release in TempestTrack: ${what}${r.time ? ` at ${timeOf(`${r.day}T${r.time}`, settings)}` : ''}`,
      role: 'note', onclick: (ev) => ev.stopPropagation() },
    icon(RELEASE_ICON[r.kind] ?? 'live_tv'), compact && r.time && h('span', { class: 'mono' }, timeOf(`${r.day}T${r.time}`, settings)),
    h('span', { class: 'clip' }, compact ? r.title : what));
  }

  function month() {
    const [first] = range();
    const names = Array.from({ length: 7 }, (_, i) => parseLocal(addDays(first, i)).toLocaleDateString('en-US', { weekday: 'short' }).toUpperCase());
    const monthKey = ui.day.slice(0, 7);
    const cells = Array.from({ length: 42 }, (_, i) => {
      const day = addDays(first, i);
      const evs = eventsOn(day);
      const dls = deadlines(day);
      const all = [...evs.map((e) => eventChip(e, day)), ...dls.map((t) => taskChip(t)), ...releasesOn(day).map((r) => releaseChip(r))];
      return h('div', { class: `cal-cell${day.slice(0, 7) !== monthKey ? ' other' : ''}${day === today() ? ' today' : ''}`,
        role: 'button', tabindex: 0, 'aria-label': `${formatDate(parseLocal(day), settings)}: ${all.length} entries. Open day.`,
        onclick: () => { ui.day = day; ui.view = 'day'; load(); },
        onkeydown: (e) => { if (e.key === 'Enter') { ui.day = day; ui.view = 'day'; load(); } } },
      h('span', { class: 'cal-num' }, String(parseLocal(day).getDate()), day === today() && h('span', { class: 'mono' }, ' TODAY')),
      all.slice(0, 3), all.length > 3 && h('span', { class: 'mono faint' }, `+${all.length - 3} more`));
    });
    return h('div', { class: 'cal-month' }, names.map((n) => h('div', { class: 'cal-dow mono' }, n)), cells);
  }

  function dayColumn(day, compact) {
    const evs = eventsOn(day);
    const dls = deadlines(day);
    return h('div', { class: `cal-col${day === today() ? ' today' : ''}` },
      h('button', { type: 'button', class: 'cal-col-head', onclick: () => { ui.day = day; ui.view = 'day'; load(); } },
        h('span', { class: 'mono' }, parseLocal(day).toLocaleDateString('en-US', { weekday: 'short' }).toUpperCase()),
        h('strong', {}, String(parseLocal(day).getDate()))),
      evs.filter((e) => e.all_day || e.start.slice(0, 10) !== day).map((e) => eventChip(e, day, compact)),
      dls.map((t) => taskChip(t, compact)),
      evs.filter((e) => !e.all_day && e.start.slice(0, 10) === day).map((e) => eventChip(e, day, compact)),
      releasesOn(day).map((r) => releaseChip(r, compact)),
      h('button', { type: 'button', class: 'btn ghost small add-here', onclick: () => newEvent(day), 'aria-label': `New appointment on ${formatDate(parseLocal(day), settings)}` }, icon('add')));
  }

  function week() {
    const [first] = range();
    return h('div', { class: 'cal-week' }, Array.from({ length: 7 }, (_, i) => dayColumn(addDays(first, i), true)));
  }

  function dayView() {
    const evs = eventsOn(ui.day);
    const dls = deadlines(ui.day);
    const rels = releasesOn(ui.day);
    if (!evs.length && !dls.length && !rels.length) {
      return emptyNote('Nothing planned for this day.', h('button', { class: 'btn primary', onclick: () => newEvent(ui.day) }, icon('add'), 'New appointment'));
    }
    return h('div', { class: 'stack' },
      dls.length > 0 && h('div', { class: 'stack' }, h('h3', {}, 'Due today'), dls.map((t) => taskChip(t, false))),
      h('div', { class: 'stack' }, evs.length > 0 && h('h3', {}, 'Appointments'), evs.map((e) => h('div', { class: 'agenda-row' },
        h('div', { class: 'mono agenda-time' }, e.all_day ? 'ALL DAY' : `${timeOf(e.start, settings)} – ${timeOf(e.end, settings)}`),
        eventChip(e, ui.day, false)))),
      rels.length > 0 && h('div', { class: 'stack' }, h('h3', {}, 'Releases'), rels.map((r) => h('div', { class: 'agenda-row' },
        h('div', { class: 'mono agenda-time' }, r.time ? timeOf(`${r.day}T${r.time}`, settings) : 'ALL DAY'), releaseChip(r, false)))),
      h('button', { class: 'btn', onclick: () => newEvent(ui.day) }, icon('add'), 'New appointment'));
  }

  function agenda() {
    const days = [];
    for (let i = 0; i < AGENDA_DAYS; i++) {
      const day = addDays(ui.day, i);
      const evs = eventsOn(day).filter((e) => e.start.slice(0, 10) === day || i === 0);
      const dls = deadlines(day);
      const rels = releasesOn(day);
      if (evs.length || dls.length || rels.length) days.push([day, evs, dls, rels]);
    }
    if (!days.length) return emptyNote(`Nothing planned in the next ${AGENDA_DAYS} days.`);
    return h('div', { class: 'stack' }, days.map(([day, evs, dls, rels]) => h('div', { class: 'agenda-day' },
      h('h3', {}, relativeDay(day, settings), h('span', { class: 'mono faint' }, ` ${shortDate(day, settings)}`)),
      dls.map((t) => taskChip(t, false)),
      evs.map((e) => h('div', { class: 'agenda-row' },
        h('div', { class: 'mono agenda-time' }, e.all_day ? 'ALL DAY' : timeOf(e.start, settings)), eventChip(e, day, false))),
      rels.map((r) => h('div', { class: 'agenda-row' },
        h('div', { class: 'mono agenda-time' }, r.time ? timeOf(`${r.day}T${r.time}`, settings) : 'ALL DAY'), releaseChip(r, false))))));
  }

  function drawSide() {
    const t0 = today();
    const soon = state.tasks.filter((t) => !t.parent_id && !t.done && t.due_date && t.due_date <= addDays(t0, 14))
      .sort((a, b) => a.due_date.localeCompare(b.due_date) || b.priority - a.priority);
    fill(side,
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('alarm'), 'Upcoming deadlines')),
        soon.length ? h('div', { class: 'stack', style: { gap: '8px' } }, soon.slice(0, 12).map((t) => h('button', { type: 'button', class: 'deadline', onclick: () => openTask(t) },
          h('span', { class: 'clip' }, t.title),
          h('span', { class: `mono ${t.due_date < t0 ? 'bad' : t.due_date === t0 ? 'accent' : 'soft'}` }, relativeDay(t.due_date, settings)))))
          : h('p', { class: 'soft' }, 'No task is due in the next two weeks.'),
        h('a', { class: 'btn small', href: '#/tasks', style: { marginTop: '12px' } }, 'All tasks')));
  }

  function draw() {
    fill(head,
      h('div', { class: 'row' },
        h('button', { class: 'btn icon-only', 'aria-label': 'Previous', onclick: () => step(-1) }, icon('chevron_left')),
        h('button', { class: 'btn small', onclick: () => { ui.day = today(); load(); } }, 'Today'),
        h('button', { class: 'btn icon-only', 'aria-label': 'Next', onclick: () => step(1) }, icon('chevron_right')),
        h('h2', {}, title())),
      h('div', { class: 'row' },
        releases.integration && h('button', { type: 'button', class: 'btn small toggle', 'aria-pressed': String(!!settings.calendar_releases),
          title: 'Show the episode and film releases TempestTrack shares', onclick: () => showReleases(!settings.calendar_releases) },
        icon(settings.calendar_releases ? 'visibility' : 'visibility_off'), 'Releases'),
        segmented(VIEWS, ui.view, (v) => { ui.view = v; load(); }, 'Calendar view')));
    fill(body, { month, week, day: dayView, agenda }[ui.view]());
    side.hidden = ui.view === 'week';  // the week columns need the room and show the deadlines themselves
    drawSide();
  }

  view.header('Calendar', 'Appointments, repeating events, task deadlines and releases',
    h('a', { class: 'btn', href: '#/reminders' }, icon('notifications'), 'Reminders'),
    h('button', { class: 'btn primary', onclick: () => newEvent(ui.view === 'month' && ui.day.slice(0, 7) !== today().slice(0, 7) ? ui.day : ui.view === 'month' ? today() : ui.day) }, icon('add'), 'New appointment'));
  await load();
  if (!items.length) draw();
  return null;
}
