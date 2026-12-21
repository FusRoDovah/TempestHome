// Learning (spec section 12): subjects, courses, notes, resources, milestones, study time, study tasks.

import { call } from '../api.js';
import { attempt, confirmDialog, field, fill, formDialog, h, icon, inputOf, select, textArea, toast } from '../dom.js';
import { relativeDay, shortDate, today } from '../format.js';
import { hours, progressBar } from '../library.js';
import { eventDialog, taskDialog } from '../planner.js';

const TABS = [['courses', 'Courses'], ['notes', 'Notes'], ['resources', 'Resources'], ['milestones', 'Milestones'], ['sessions', 'Study log'], ['plan', 'Tasks & times']];

export async function learning(view) {
  const { boot } = view.app;
  const plannerOn = boot.modules.some((m) => m.id === 'tasks' && m.enabled);
  let state = await call('learning');
  let planner = plannerOn ? await call('planner') : null;
  if (!view.current()) return null;
  const ui = { subject: state.subjects[0]?.id ?? null, tab: 'courses' };

  view.header('Learning', 'Subjects, courses, notes and study time',
    h('button', { class: 'btn primary', onclick: () => editSubject({}) }, icon('add'), 'New subject'));
  const side = h('div', { class: 'card low side-list' });
  const main = h('div', { class: 'stack grow-col' });
  view.add(h('div', { class: 'split' }, side, main));

  const current = () => state.subjects.find((s) => s.id === ui.subject);
  async function update(work, message) {
    const next = await attempt(work);
    if (next) { state = next; draw(); if (message) toast(message); }
  }

  async function editSubject(s) {
    const isNew = !s.id;
    const name = inputOf('text', s.name, { maxlength: 80, required: true, placeholder: 'e.g. Systems Programming (Rust)' });
    const goal = inputOf('text', s.goal, { maxlength: 300, placeholder: 'What do you want to reach?' });
    const status = select([['active', 'Active'], ['paused', 'Paused'], ['done', 'Done']], s.status ?? 'active', { 'aria-label': 'Status' });
    const description = textArea(s.description, { maxlength: 2000 });
    const next = await formDialog({
      title: isNew ? 'New subject' : 'Edit subject', confirm: isNew ? 'Add' : 'Save',
      extra: isNew ? [] : [{ label: 'Delete', icon: 'delete', danger: true, run: async () => {
        if (!await confirmDialog({ title: `Delete “${s.name}”?`, body: h('p', { class: 'soft' }, 'Its courses, notes, resources, milestones and study log are removed. Tasks and appointments stay in the planner.'), confirm: 'Delete', danger: true })) return undefined;
        return call('subject_delete', { subject: s.id });
      } }],
      body: [field('Name', name), field('Goal', goal), field('Status', status), field('Description', description)],
      submit: () => call('subject_save', { subject: { id: s.id, name: name.value, goal: goal.value, status: status.value, description: description.value } }),
    });
    if (next) { state = next; if (next.saved) ui.subject = next.saved.id; if (!current()) ui.subject = state.subjects[0]?.id ?? null; draw(); }
  }

  async function editCourse(c) {
    const isNew = !c.id;
    const title = inputOf('text', c.title, { maxlength: 200, required: true });
    const provider = inputOf('text', c.provider, { maxlength: 80, placeholder: 'e.g. a book, a website, a school' });
    const url = inputOf('url', c.url, { maxlength: 2000, placeholder: 'https://… (optional)' });
    const lessons = inputOf('number', c.lessons, { min: 1, max: 10000, placeholder: 'optional' });
    const done = inputOf('number', c.done_lessons ?? 0, { min: 0, max: 10000 });
    const status = select([['active', 'Active'], ['planned', 'Planned'], ['done', 'Done']], c.status ?? 'active', { 'aria-label': 'Status' });
    const notes = textArea(c.notes, { maxlength: 5000 });
    const next = await formDialog({
      title: isNew ? 'New course' : 'Edit course', confirm: isNew ? 'Add' : 'Save', wide: true,
      extra: isNew ? [] : [{ label: 'Delete', icon: 'delete', danger: true, run: async () => {
        if (!await confirmDialog({ title: `Delete “${c.title}”?`, confirm: 'Delete', danger: true })) return undefined;
        return call('course_delete', { course: c.id });
      } }],
      body: [field('Title', title), h('div', { class: 'grid form-two' }, field('From', provider), field('Status', status)),
        field('Link', url), h('div', { class: 'grid form-two' }, field('Lessons', lessons), field('Lessons done', done)), field('Notes', notes)],
      submit: () => call('course_save', { course: { id: c.id, subject_id: ui.subject, title: title.value, provider: provider.value, url: url.value,
        lessons: lessons.value ? Number(lessons.value) : null, done_lessons: Number(done.value || 0), status: status.value, notes: notes.value } }),
    });
    if (next) { state = next; draw(); }
  }

  async function editEntry(kind, e = {}) {
    const isNew = !e.id;
    const s = current();
    const title = inputOf('text', e.title, { maxlength: 200, required: kind !== 'session' });
    const body = textArea(e.body, { maxlength: 20000, rows: kind === 'note' ? 10 : 3 });
    const url = inputOf('url', e.url, { maxlength: 2000, placeholder: 'https://…' });
    const day = inputOf('date', e.day ?? (kind === 'session' ? today() : ''));
    const minutes = inputOf('number', e.minutes ?? 30, { min: 1, max: 1440 });
    const course = select([['', 'No course'], ...s.courses.map((c) => [c.id, c.title])], e.course_id ?? '', { 'aria-label': 'Course' });
    const names = { note: 'note', resource: 'resource', milestone: 'milestone', session: 'study time' };
    const parts = {
      note: [field('Title', title), field('Note', body), field('Course', course)],
      resource: [field('Title', title), field('Link', url), field('Description', body), field('Course', course)],
      milestone: [field('Milestone', title), field('Target date', day), field('Description', body)],
      session: [h('div', { class: 'grid form-two' }, field('Date', day), field('Minutes', minutes)), field('What you did', title), field('Course', course)],
    }[kind];
    const next = await formDialog({
      title: `${isNew ? 'New' : 'Edit'} ${names[kind]}`, confirm: isNew ? 'Add' : 'Save', wide: kind === 'note',
      extra: isNew ? [] : [{ label: 'Delete', icon: 'delete', danger: true, run: async () => {
        if (!await confirmDialog({ title: 'Delete this entry?', confirm: 'Delete', danger: true })) return undefined;
        return call('study_delete', { entry: e.id });
      } }],
      body: parts,
      submit: () => call('study_save', { entry: { id: e.id, kind, subject_id: s.id, course_id: course.value || null, title: title.value,
        body: body.value, url: url.value, day: day.value || null, minutes: kind === 'session' ? Number(minutes.value) : null } }),
    });
    if (next) { state = next; draw(); }
  }

  const openLink = (url) => attempt(() => call('open_link', { url }));

  function tab(s) {
    const of = (kind) => s.entries.filter((e) => e.kind === kind);
    const addBtn = (label, run) => h('button', { class: 'btn small', onclick: run }, icon('add'), label);
    if (ui.tab === 'courses') {
      return [addBtn('Course', () => editCourse({})), s.courses.length ? s.courses.map((c) => h('div', { class: 'task' },
        h('span', { class: 'check' }, icon(c.status === 'done' ? 'check_circle' : 'school', c.status === 'done')),
        h('div', { class: 'task-main' }, h('button', { type: 'button', class: 'task-title', onclick: () => editCourse(c) }, c.title),
          h('div', { class: 'row' }, c.provider && h('span', { class: 'soft' }, c.provider), h('span', { class: 'chip soft' }, c.status),
            c.url && h('button', { class: 'chip soft', type: 'button', onclick: () => openLink(c.url) }, icon('open_in_new'), 'Open')),
          c.lessons && h('div', { class: 'row' }, h('div', { class: 'grow' }, progressBar(c.progress, `${c.title} progress`)),
            h('span', { class: 'mono soft' }, `${c.done_lessons} / ${c.lessons} lessons`))),
        h('div', { class: 'row task-actions' }, c.lessons && [
          h('button', { class: 'btn ghost icon-only', title: 'One lesson less', 'aria-label': `One lesson less in ${c.title}`, onclick: () => update(() => call('course_step', { course: c.id, by: -1 })) }, icon('remove')),
          h('button', { class: 'btn small', title: 'One lesson done', onclick: () => update(() => call('course_step', { course: c.id, by: 1 }), 'Lesson done.') }, icon('add'), 'Lesson')]))) : h('p', { class: 'soft' }, 'No courses yet.')];
    }
    if (ui.tab === 'notes') {
      return [addBtn('Note', () => editEntry('note')), of('note').length ? h('div', { class: 'note-grid' }, of('note').map((n) =>
        h('button', { type: 'button', class: 'note', onclick: () => editEntry('note', n) }, h('strong', {}, n.title), h('p', { class: 'soft clamp4' }, n.body))))
        : h('p', { class: 'soft' }, 'No notes yet.')];
    }
    if (ui.tab === 'resources') {
      return [addBtn('Resource', () => editEntry('resource')), of('resource').length ? of('resource').map((r) => h('div', { class: 'task' },
        h('span', { class: 'check' }, icon('link')),
        h('div', { class: 'task-main' }, h('button', { type: 'button', class: 'task-title', onclick: () => editEntry('resource', r) }, r.title), r.body && h('p', { class: 'soft clamp' }, r.body)),
        h('div', { class: 'row task-actions' }, r.url && h('button', { class: 'btn small', onclick: () => openLink(r.url) }, icon('open_in_new'), 'Open'))))
        : h('p', { class: 'soft' }, 'Links to books, videos, documentation… They open in your browser.')];
    }
    if (ui.tab === 'milestones') {
      return [addBtn('Milestone', () => editEntry('milestone')), of('milestone').length ? of('milestone').map((m) => h('div', { class: `task${m.done_at ? ' done' : ''}` },
        h('button', { type: 'button', class: 'check', role: 'checkbox', 'aria-checked': String(!!m.done_at), 'aria-label': `${m.title} reached`,
          onclick: () => update(() => call('milestone_done', { entry: m.id, done: !m.done_at }), m.done_at ? null : 'Milestone reached!') }, icon(m.done_at ? 'check_circle' : 'flag', !!m.done_at)),
        h('div', { class: 'task-main' }, h('button', { type: 'button', class: 'task-title', onclick: () => editEntry('milestone', m) }, m.title),
          m.day && h('span', { class: `chip ${!m.done_at && m.day < today() ? 'bad' : 'soft'}` }, relativeDay(m.day, boot.settings))), h('span')))
        : h('p', { class: 'soft' }, 'Milestones show how far you have come.')];
    }
    if (ui.tab === 'sessions') {
      const sessions = of('session');
      return [addBtn('Log study time', () => editEntry('session')), sessions.length ? h('table', { class: 'list' }, h('tbody', {}, sessions.map((x) =>
        h('tr', { onclick: () => editEntry('session', x), class: 'clickable' }, h('td', { class: 'mono' }, shortDate(x.day, boot.settings)), h('td', {}, x.title),
          h('td', { class: 'soft' }, s.courses.find((c) => c.id === x.course_id)?.title ?? ''), h('td', { class: 'mono' }, `${x.minutes} min`)))))
        : h('p', { class: 'soft' }, 'Record the time you study to see your progress over weeks.')];
    }
    // tasks and appointments of this subject in the planner
    if (!plannerOn) return [h('p', { class: 'soft' }, 'Switch on the module “Calendar & Tasks” to plan study tasks and study times for this subject.')];
    const tasks = planner.tasks.filter((t) => !t.parent_id && t.category === s.name);
    const events = planner.events.filter((e) => e.category === s.name);
    return [h('div', { class: 'row' },
      h('button', { class: 'btn small', onclick: async () => { const n = await taskDialog(planner, { category: s.name, priority: 2 }); if (n) { planner = n; draw(); toast('Study task added.'); } } }, icon('add_task'), 'Study task'),
      h('button', { class: 'btn small', onclick: async () => { const n = await eventDialog(planner, { title: `Study: ${s.name}`, category: s.name, start: `${today()}T18:00`, end: `${today()}T19:00` }); if (n) { planner = n; draw(); toast('Study time planned.'); } } }, icon('event'), 'Plan study time')),
      h('p', { class: 'mono faint' }, `Tasks and appointments with the category “${s.name}” belong to this subject. They also appear in Tasks and Calendar.`),
      tasks.map((t) => h('div', { class: `task${t.done ? ' done' : ''}` }, h('span', { class: 'check' }, icon(t.done ? 'check_circle' : 'radio_button_unchecked', t.done)),
        h('div', { class: 'task-main' }, h('button', { type: 'button', class: 'task-title', onclick: async () => { const n = await taskDialog(planner, t); if (n) { planner = n; draw(); } } }, t.title),
          t.due_date && h('span', { class: 'chip soft' }, relativeDay(t.due_date, boot.settings))), h('span'))),
      events.map((e) => h('div', { class: 'task' }, h('span', { class: 'check' }, icon('event')),
        h('div', { class: 'task-main' }, h('button', { type: 'button', class: 'task-title', onclick: async () => { const n = await eventDialog(planner, e); if (n) { planner = n; draw(); } } }, e.title),
          h('span', { class: 'chip soft' }, `${e.repeat || shortDate(e.start.slice(0, 10), boot.settings)}`)), h('span'))),
      !tasks.length && !events.length && h('p', { class: 'soft' }, 'Nothing planned for this subject yet.')];
  }

  function draw() {
    if (!current()) ui.subject = state.subjects[0]?.id ?? null;
    fill(side, h('nav', { class: 'stack side-nav', 'aria-label': 'Subjects' },
      state.subjects.map((s) => h('button', { type: 'button', 'aria-current': s.id === ui.subject ? 'page' : null, onclick: () => { ui.subject = s.id; draw(); } },
        icon(s.status === 'done' ? 'task_alt' : s.status === 'paused' ? 'pause_circle' : 'school'), h('span', { class: 'grow clip' }, s.name),
        s.progress !== null && h('span', { class: 'mono faint' }, `${s.progress}%`))),
      !state.subjects.length && h('p', { class: 'soft', style: { padding: '8px' } }, 'No subjects yet.'),
      h('div', { class: 'mono faint', style: { padding: '8px' } }, `This week: ${hours(state.totals.minutes_week)} · this month: ${hours(state.totals.minutes_month)}`)));
    const s = current();
    if (!s) {
      fill(main, h('div', { class: 'muted-box soft empty' }, h('p', {}, 'Organise what you learn: subjects with courses, notes, links, milestones and study time.'),
        h('button', { class: 'btn primary', onclick: () => editSubject({}) }, icon('add'), 'New subject')));
      return;
    }
    fill(main,
      h('section', { class: 'card' },
        h('div', { class: 'card-head' }, h('div', {}, h('h2', {}, s.name), s.goal && h('p', { class: 'soft' }, `Goal: ${s.goal}`)),
          h('button', { class: 'btn small', onclick: () => editSubject(s) }, icon('edit'), 'Edit')),
        s.description && h('p', { class: 'soft', style: { marginBottom: '12px' } }, s.description),
        h('div', { class: 'row' }, h('div', { class: 'grow' }, progressBar(s.progress ?? 0, `${s.name} progress`)),
          h('span', { class: 'mono soft' }, s.progress === null ? 'No progress yet' : `${s.progress}%`)),
        h('p', { class: 'mono faint', style: { marginTop: '8px' } }, `Studied ${hours(s.minutes_week)} this week · ${hours(s.minutes_total)} in total`)),
      h('section', { class: 'card task-list' },
        h('div', { class: 'segmented', role: 'tablist', 'aria-label': 'Parts of the subject', style: { margin: '8px 0 12px' } }, TABS.map(([k, n]) =>
          h('button', { type: 'button', role: 'tab', 'aria-selected': String(ui.tab === k), 'aria-pressed': String(ui.tab === k), onclick: () => { ui.tab = k; draw(); } }, n))),
        h('div', { class: 'stack' }, tab(s))));
  }

  draw();
  return null;
}
