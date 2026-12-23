// The home dashboard (spec section 5): widgets of enabled modules, which the user can add, remove,
// rearrange, resize, configure and hide, and arrangements saved as layouts. Only real data is shown.

import { call } from '../api.js';
import { attempt, confirmDialog, field, fill, formDialog, h, icon, inputOf, select, toast } from '../dom.js';
import { formatDate, formatTime, greeting, isoDay, relativeDay, shortDate, timeOf, today } from '../format.js';
import { APP_NAMES, ITEM_ICON, KIND_ICON, hours, money, openShortcut, progressBar } from '../library.js';
import { priorityChip } from '../planner.js';

const SYMBOL = {
  welcome: 'waving_hand', clock: 'schedule', activity: 'history', theme: 'palette', 'tempest-apps': 'apps', shortcuts: 'bolt',
  today: 'today', priorities: 'priority_high', agenda: 'event', reminders: 'notifications', week: 'date_range',
  finance: 'account_balance_wallet', learning: 'school', reading: 'auto_stories', 'continue-reading': 'menu_book', games: 'sports_esports', media: 'play_circle', editing: 'handyman',
  'vrchat-projects': 'view_in_ar',
};
const PAGE = {
  theme: 'themes', 'tempest-apps': 'apps', shortcuts: 'apps', today: 'tasks', priorities: 'tasks', agenda: 'calendar', reminders: 'reminders',
  week: 'calendar', finance: 'finance', learning: 'learning', reading: 'reading', 'continue-reading': 'reading', games: 'games', media: 'media', editing: 'editing', 'vrchat-projects': 'vrchat',
};
const SIZE_NAME = { s: 'Small', m: 'Medium', l: 'Wide' };
const MODE_NAME = { 'global-with-overrides': 'Global with overrides', global: 'Global', individual: 'Individual' };

export async function dashboard(view) {
  const { boot } = view.app;
  const settings = boot.settings;
  let state = await call('dashboard');
  if (!view.current()) return null;
  let editing = false;
  let dragged = null;

  const grid = h('div', { class: 'widget-grid' });
  const tray = h('div');
  const tools = h('div', { class: 'row' });
  view.header('Personal Dashboard', formatDate(new Date(), settings), tools);
  view.add(tray, grid);

  // one timer for every clock on the page
  const ticking = [];
  const timer = setInterval(() => { const t = new Date(); for (const tick of ticking) tick(t); }, 1000);

  async function apply(work, message) {
    const next = await attempt(work);
    if (next) { state = next; draw(); if (message) toast(message); }
  }
  const reload = () => apply(() => call('dashboard'));

  // ---- widget contents ---------------------------------------------------------------------
  const none = (text) => h('p', { class: 'soft' }, text);
  const when = (moment) => (moment.length > 10 ? `${relativeDay(moment.slice(0, 10), settings)}, ${timeOf(moment, settings)}` : relativeDay(moment, settings));

  function itemRow(item, appName) {
    return h('div', { class: 'activity-row' }, icon(ITEM_ICON[item.kind] ?? 'history'),
      h('div', { class: 'grow-col' }, h('div', { class: 'clip' }, item.title),
        h('div', { class: 'mono faint clip' }, [appName, item.subtitle].filter(Boolean).join(' · ')),
        item.progress !== null && progressBar(Math.round(item.progress * 100), `${item.title} progress`)),
      item.at && h('span', { class: 'mono faint' }, shortDate(new Date(item.at), settings, false)));
  }

  function sharedNote(apps) {
    const names = apps.map((a) => APP_NAMES[a]).join(', ');
    return none(`Nothing shared yet. ${names} show${apps.length === 1 ? 's' : ''} up here once ${apps.length === 1 ? 'it shares' : 'they share'} recent activity (Settings → Integrations).`);
  }

  const RENDER = {
    welcome(_, w) {
      const hello = h('h2', {}, `${greeting(new Date())}.`);
      const dateLine = h('p', { class: 'soft' }, formatDate(new Date(), settings));
      const clock = h('div', { class: 'clock' }, formatTime(new Date(), settings));
      ticking.push((t) => { hello.textContent = `${greeting(t)}.`; dateLine.textContent = formatDate(t, settings); clock.textContent = formatTime(t, settings); });
      return h('div', { class: 'hero' }, h('div', { class: 'stack' }, hello, dateLine,
        w.size === 'l' && h('p', { class: 'mono faint' }, 'Everything here is stored on this computer.')), clock);
    },
    clock(_, w) {
      const clock = h('div', { class: 'clock' }, formatTime(new Date(), settings, w.config.seconds));
      const day = h('p', { class: 'soft' }, formatDate(new Date(), settings));
      ticking.push((t) => { clock.textContent = formatTime(t, settings, w.config.seconds); day.textContent = formatDate(t, settings); });
      return h('div', { class: 'stack center' }, clock, day);
    },
    theme(d) {
      return h('div', { class: 'stack' },
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Global theme'), h('strong', { class: 'clip' }, d.name)),
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Mode'), h('span', {}, MODE_NAME[d.mode] ?? d.mode)),
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Apps with their own theme'), h('span', {}, String(d.own))));
    },
    'tempest-apps'(apps) {
      return h('div', { class: 'app-tiles' }, apps.map((a) => (a.installed
        ? h('button', { type: 'button', class: 'app-tile', title: `Open ${a.name}`,
            onclick: () => attempt(async () => { await call('app_launch', { app: a.id }); toast(`${a.name} is starting.`); }) },
          icon(a.icon), h('div', {}, h('strong', {}, a.name), h('div', { class: 'mono soft' }, a.version ? `v${a.version}` : 'Installed')))
        : h('a', { class: 'app-tile off', href: '#/apps', title: `Install ${a.name}` },
          icon(a.icon), h('div', {}, h('strong', {}, a.name), h('div', { class: 'mono faint' }, 'Not installed'))))));
    },
    shortcuts(list, w) {
      if (!list.length) return none(w.config.only === 'pinned' ? 'No pinned shortcuts. Pin some on the Applications page.' : 'Add programs, folders, files and web pages on the Applications page.');
      return h('div', { class: 'quick-grid' }, list.map((s) => h('button', { type: 'button', class: 'quick', disabled: s.missing ? true : null,
        title: s.missing ? `Not found: ${s.target}` : `Open ${s.target}`, onclick: async () => { if (await openShortcut(s)) toast(`${s.title} opened.`); } },
      icon(KIND_ICON[s.kind]), h('span', { class: 'clip' }, s.title))));
    },
    activity(items) {
      return items.length ? h('div', { class: 'stack activity' }, items.map((i) => itemRow(i, APP_NAMES[i.app])))
        : sharedNote(['tempestplayer', 'tempestwatch', 'tempestdl', 'tempestread', 'tempestedit']);
    },
    today(d) {
      const rows = d.tasks.map((t) => h('div', { class: 'mini-task' },
        h('button', { type: 'button', class: 'check', role: 'checkbox', 'aria-checked': 'false', 'aria-label': `${t.title} done`,
          onclick: () => apply(async () => { await call('task_done', { task: t.id, done: true }); return call('dashboard'); }, 'Task done.') }, icon('radio_button_unchecked')),
        h('span', { class: 'grow clip' }, t.title), priorityChip(t.priority),
        t.due_date < today() ? h('span', { class: 'chip bad' }, relativeDay(t.due_date, settings)) : t.due_time && h('span', { class: 'mono soft' }, t.due_time)));
      return h('div', { class: 'stack' }, rows.length ? rows : none('Nothing due today.'),
        d.done_today > 0 && h('p', { class: 'mono good' }, `${d.done_today} done today`));
    },
    priorities(tasks) {
      return tasks.length ? h('div', { class: 'stack' }, tasks.map((t) => h('div', { class: 'mini-task' }, priorityChip(t.priority),
        h('span', { class: 'grow clip' }, t.title), t.due_date && h('span', { class: `mono ${t.due_date < today() ? 'bad' : 'soft'}` }, relativeDay(t.due_date, settings)))))
        : none('No important open tasks.');
    },
    agenda(events, w) {
      return events.length ? h('div', { class: 'stack' }, events.map((e) => h('div', { class: 'mini-task' }, icon(e.recurring ? 'event_repeat' : 'event'),
        h('span', { class: 'grow clip' }, e.title), h('span', { class: 'mono soft' }, e.all_day ? relativeDay(e.day, settings) : when(e.start)))))
        : none(`No appointments in the next ${w.config.days} days.`);
    },
    reminders(list) {
      return list.length ? h('div', { class: 'stack' }, list.map((r) => h('div', { class: 'mini-task' }, icon(r.snoozed ? 'snooze' : 'notifications'),
        h('span', { class: 'grow clip' }, r.title), h('span', { class: `mono ${r.due < `${today()}T` ? 'bad' : 'soft'}` }, when(r.due)))))
        : none('No open reminders.');
    },
    week(d) {
      return h('div', { class: 'week-strip' }, d.days.map((day) => h('div', { class: `week-day${day.day === today() ? ' today' : ''}` },
        h('div', { class: 'mono soft' }, shortDate(day.day, settings)),
        day.events.slice(0, 3).map((e) => h('div', { class: 'week-item clip', title: e.title }, e.all_day ? '' : `${timeOf(e.start, settings)} `, e.title)),
        day.events.length > 3 && h('div', { class: 'mono faint' }, `+${day.events.length - 3} more`),
        day.tasks.length > 0 && h('div', { class: 'mono accent' }, `${day.tasks.length} task${day.tasks.length === 1 ? '' : 's'} due`))));
    },
    finance(d, w) {
      const top = d.budgets.slice().sort((a, b) => b.spent / b.cents - a.spent / a.cents).slice(0, w.size === 's' ? 1 : 3);
      return h('div', { class: 'stack' },
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Income'), h('strong', { class: 'good' }, money(d.income, settings))),
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Expenses'), h('strong', { class: 'bad' }, money(d.expense, settings))),
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Net this month'), h('strong', { class: d.net >= 0 ? 'good' : 'bad' }, money(d.net, settings, true))),
        top.map((b) => h('div', { class: 'stack', style: { gap: '4px' } }, h('div', { class: 'spread mono soft' }, h('span', {}, b.category), h('span', {}, `${Math.round(100 * b.spent / b.cents)}%`)),
          h('div', { class: b.spent > b.cents ? 'over' : '' }, progressBar(Math.round(100 * b.spent / b.cents), `${b.category} budget`)))));
    },
    learning(d) {
      return h('div', { class: 'stack' }, h('p', { class: 'mono soft' }, `This week ${hours(d.totals.minutes_week)} · this month ${hours(d.totals.minutes_month)}`),
        d.subjects.length ? d.subjects.map((s) => h('div', { class: 'stack', style: { gap: '4px' } }, h('div', { class: 'spread' }, h('span', { class: 'clip' }, s.name),
          h('span', { class: 'mono soft' }, s.progress === null ? '–' : `${s.progress}%`)), progressBar(s.progress ?? 0, `${s.name} progress`)))
          : none('No active subjects.'));
    },
    reading(d) {
      const pct = d.goal ? Math.round(100 * d.stats.finished / d.goal) : null;
      return h('div', { class: 'stack' },
        d.goal ? h('div', { class: 'stack', style: { gap: '4px' } }, h('div', { class: 'spread' }, h('strong', {}, `${d.stats.finished} / ${d.goal} books`), h('span', { class: 'mono soft' }, `${d.year}`)),
          progressBar(pct, 'Reading goal')) : h('p', { class: 'mono soft' }, `${d.stats.finished} books finished in ${d.year}`),
        d.books.length ? d.books.map((b) => h('div', { class: 'stack', style: { gap: '4px' } }, h('span', { class: 'clip' }, b.title),
          b.progress !== null && progressBar(b.progress, `${b.title} progress`))) : none('No book in progress.'));
    },
    'continue-reading'(d) {
      if (!d.enabled) return none('Showing TempestRead’s books is switched off in Settings → Integrations.');
      if (!d.shared) {
        return d.installed ? none('TempestRead shares the books you are reading once it has run (Settings → Tempest Apps there).')
          : h('div', { class: 'stack' }, none('TempestRead is not installed. The books you read there show up here.'),
            boot.modules.some((m) => m.id === 'applications' && m.enabled) && h('a', { class: 'btn small', href: '#/apps' }, icon('download'), 'Install TempestRead'));
      }
      if (!d.items.length) return none('Nothing being read in TempestRead.');
      return h('div', { class: 'stack activity' }, d.items.map((item) => h('div', { class: 'activity-row' }, icon(item.path ? 'auto_stories' : 'new_releases'),
        h('div', { class: 'grow-col' }, h('div', { class: 'clip' }, item.title),
          item.subtitle && h('div', { class: 'mono faint clip' }, item.subtitle),
          item.progress !== null && progressBar(Math.round(item.progress * 100), `${item.title} progress`)),
        item.path && d.installed
          ? h('button', { type: 'button', class: 'btn ghost icon-only', title: 'Continue in TempestRead', 'aria-label': `Continue ${item.title}`,
            onclick: () => attempt(async () => { await call('activity_open', { app: 'tempestread', path: item.path }); toast(`Opening “${item.title}” in TempestRead.`); }) }, icon('play_arrow'))
          : item.at && h('span', { class: 'mono faint' }, shortDate(new Date(item.at), settings, false)))));
    },
    games(d) {
      return h('div', { class: 'stack' }, h('p', { class: 'mono soft' }, `${d.stats.total} games · ${hours(d.stats.minutes)} played · ${d.stats.backlog} in backlog`),
        d.playing.length ? d.playing.map((g) => h('div', { class: 'mini-task' }, icon('sports_esports'), h('span', { class: 'grow clip' }, g.title),
          h('span', { class: 'mono soft' }, hours(g.minutes)))) : none('Nothing marked as playing.'));
    },
    media(d) {
      const apps = Object.keys(d.apps);
      return h('div', { class: 'stack' }, d.items.length ? h('div', { class: 'stack activity' }, d.items.map((i) => itemRow(i, APP_NAMES[i.app]))) : sharedNote(apps),
        h('p', { class: 'mono faint' }, `${d.shortcuts} media shortcut${d.shortcuts === 1 ? '' : 's'}`));
    },
    'vrchat-projects'(d) {
      if (!d.vcc) return none('The VRChat Creator Companion was not found on this computer.');
      if (!d.projects.length) return none('The Creator Companion has no projects yet.');
      const kind = { avatar: 'person', world: 'public' };
      return h('div', { class: 'stack activity' }, d.projects.map((p) => h('div', { class: 'activity-row' }, icon(kind[p.kind] ?? 'deployed_code'),
        h('div', { class: 'grow-col' }, h('div', { class: 'clip', title: p.path }, p.name),
          h('div', { class: 'mono faint clip' }, [p.unity && `Unity ${p.unity}${p.unity_ok ? '' : ' (old)'}`, p.open ? 'open in Unity'
            : p.last_opened && relativeDay(isoDay(new Date(p.last_opened)), settings)].filter(Boolean).join(' · '))),
        h('button', { type: 'button', class: 'btn ghost icon-only', disabled: !p.editor || p.open,
          title: p.open ? 'Already open in Unity' : p.editor ? `Open in Unity ${p.unity}` : `Unity ${p.unity} is not installed`, 'aria-label': `Open ${p.name} in Unity`,
          onclick: () => attempt(async () => { await call('vrchat_open', { path: p.path }); toast(`${p.name} is opening in Unity ${p.unity}.`); reload(); }) },
        icon('play_arrow')))),
      d.total > d.projects.length && h('a', { class: 'mono faint', href: '#/vrchat' }, `All ${d.total} projects`));
    },
    editing(d) {
      return h('div', { class: 'stack' }, d.items.length ? h('div', { class: 'stack activity' }, d.items.map((i) => itemRow(i, null)))
        : none(d.installed ? 'TempestEdit has not shared recent work yet.' : 'TempestEdit is not installed.'),
      h('p', { class: 'mono faint' }, d.shortcuts === 1 ? '1 favorite file or folder' : `${d.shortcuts} favorite files and folders`));
    },
  };

  // ---- editing the layout ---------------------------------------------------------------------
  async function configure(w) {
    const controls = w.options.map((o) => {
      const control = select(o.choices.map(([, name], i) => [String(i), name]), String(o.choices.findIndex(([v]) => v === w.config[o.key])), { 'aria-label': o.label });
      return [o, control];
    });
    await apply(() => formDialog({
      title: `${w.name}: settings`, confirm: 'Save',
      body: controls.map(([o, c]) => field(o.label, c)),
      submit: () => call('widget_update', { widget: w.id, config: Object.fromEntries(controls.map(([o, c]) => [o.key, o.choices[Number(c.value)][0]])) }),
    }));
  }

  function move(w, step) {
    const ids = state.widgets.map((x) => x.id);
    const i = ids.indexOf(w.id);
    const j = i + step;
    if (j < 0 || j >= ids.length) return;
    [ids[i], ids[j]] = [ids[j], ids[i]];
    apply(() => call('widget_order', { widgets: ids }));
  }

  function dropOn(target) {
    if (!dragged || dragged === target.id) return;
    const ids = state.widgets.map((x) => x.id).filter((id) => id !== dragged);
    ids.splice(ids.indexOf(target.id), 0, dragged);
    apply(() => call('widget_order', { widgets: ids }));
  }

  function editBar(w, index) {
    const last = index === state.widgets.length - 1;
    return h('div', { class: 'widget-tools' }, h('div', { class: 'row' },
      h('span', { class: 'drag', title: 'Drag to move', 'aria-hidden': 'true' }, icon('drag_indicator')),
      h('button', { class: 'btn ghost icon-only', title: 'Move earlier', 'aria-label': `Move ${w.name} earlier`, disabled: index === 0 ? true : null, onclick: () => move(w, -1) }, icon('arrow_back')),
      h('button', { class: 'btn ghost icon-only', title: 'Move later', 'aria-label': `Move ${w.name} later`, disabled: last ? true : null, onclick: () => move(w, 1) }, icon('arrow_forward')),
      w.sizes.length > 1 && h('div', { class: 'segmented small', role: 'group', 'aria-label': `Size of ${w.name}` }, w.sizes.map((size) =>
        h('button', { type: 'button', 'aria-pressed': String(w.size === size), title: SIZE_NAME[size], onclick: () => apply(() => call('widget_update', { widget: w.id, size })) }, size.toUpperCase())))),
      h('div', { class: 'row' },
      w.options.length > 0 && h('button', { class: 'btn ghost icon-only', title: 'Settings', 'aria-label': `Settings of ${w.name}`, onclick: () => configure(w) }, icon('settings')),
      h('button', { class: 'btn ghost icon-only', title: w.hidden ? 'Show' : 'Hide', 'aria-label': `${w.hidden ? 'Show' : 'Hide'} ${w.name}`,
        onclick: () => apply(() => call('widget_update', { widget: w.id, hidden: !w.hidden })) }, icon(w.hidden ? 'visibility' : 'visibility_off')),
      h('button', { class: 'btn ghost icon-only', title: 'Remove', 'aria-label': `Remove ${w.name}`, onclick: () => apply(() => call('widget_remove', { widget: w.id }), `${w.name} removed. Add it again with “Add widget”.`) }, icon('close'))));
  }

  function frame(w, index) {
    const data = state.data[w.id];
    let body;
    if (w.hidden) body = none('Hidden. Only shown while you customize.');
    else if (data?.error) body = h('p', { class: 'bad' }, data.error);
    else body = RENDER[w.kind](data, w);
    const plain = w.kind === 'welcome';
    const card = h('section', { class: `card widget size-${w.size}${w.hidden ? ' is-hidden' : ''}${editing ? ' editing' : ''}`, 'aria-label': w.name, 'data-id': w.id },
      editing && editBar(w, index),
      !plain && h('div', { class: 'card-head' }, h('h2', {}, icon(SYMBOL[w.kind]),
        PAGE[w.kind] && !editing ? h('a', { class: 'widget-link', href: `#/${PAGE[w.kind]}`, title: `Open ${w.name}` }, w.name) : w.name)),
      body);
    if (editing) {
      card.draggable = true;
      card.addEventListener('dragstart', (e) => { dragged = w.id; e.dataTransfer.effectAllowed = 'move'; card.classList.add('dragging'); });
      card.addEventListener('dragend', () => { dragged = null; card.classList.remove('dragging'); });
      card.addEventListener('dragover', (e) => { if (dragged && dragged !== w.id) { e.preventDefault(); card.classList.add('drop'); } });
      card.addEventListener('dragleave', () => card.classList.remove('drop'));
      card.addEventListener('drop', (e) => { e.preventDefault(); card.classList.remove('drop'); dropOn(w); });
    }
    return card;
  }

  async function saveLayout() {
    const name = inputOf('text', '', { maxlength: 60, required: true, placeholder: 'e.g. Work week' });
    await apply(() => formDialog({ title: 'Save this layout', confirm: 'Save', body: [field('Name', name, 'A layout with the same name is replaced.')],
      submit: () => call('layout_save', { name: name.value }) }), 'Layout saved.');
  }

  async function useLayout(layout) {
    if (!await confirmDialog({ title: `Use “${layout.name}”?`, body: h('p', { class: 'soft' }, 'The widgets on the dashboard are replaced. Save the current layout first if you want to keep it.'), confirm: 'Use layout' })) return;
    apply(() => call('layout_apply', { layout: layout.id }), `Layout “${layout.name}” in use.`);
  }

  function drawTray() {
    if (!editing) { fill(tray); return; }
    const own = state.layouts.filter((l) => !l.builtin);
    fill(tray, h('section', { class: 'card low customize' },
      h('div', { class: 'card-head' }, h('h2', {}, icon('add_circle'), 'Add widget')),
      state.addable.length ? h('div', { class: 'row' }, state.addable.map((a) => h('button', { class: 'btn small', onclick: () => apply(() => call('widget_add', { kind: a.kind }), `${a.name} added at the end.`) },
        icon(SYMBOL[a.kind]), a.name))) : none('Every widget of your switched-on modules is on the dashboard. Switch on more modules for more widgets.'),
      h('div', { class: 'card-head', style: { marginTop: '16px' } }, h('h2', {}, icon('dashboard_customize'), 'Layouts')),
      h('div', { class: 'row' },
        state.layouts.map((l) => h('span', { class: 'layout-chip' },
          h('button', { class: 'btn small', onclick: () => useLayout(l) }, l.builtin ? icon('auto_awesome') : icon('bookmark'), l.name),
          !l.builtin && h('button', { class: 'btn ghost icon-only', title: 'Delete layout', 'aria-label': `Delete layout ${l.name}`,
            onclick: async () => { if (await confirmDialog({ title: `Delete layout “${l.name}”?`, confirm: 'Delete', danger: true })) apply(() => call('layout_delete', { layout: l.id })); } }, icon('delete')))),
        h('button', { class: 'btn small primary', onclick: saveLayout }, icon('save'), 'Save current layout')),
      h('p', { class: 'mono faint' }, `Drag widgets or use the arrows to move them. Sizes: S is one column, M two, L the full width.${own.length ? '' : ' Saved layouts remember widgets, sizes and settings.'}`)));
  }

  function draw() {
    ticking.length = 0;
    fill(tools,
      editing && h('a', { class: 'btn', href: '#/modules' }, icon('tune'), 'Modules'),
      h('button', { class: `btn${editing ? ' primary' : ''}`, onclick: () => { editing = !editing; draw(); } },
        icon(editing ? 'check' : 'dashboard_customize'), editing ? 'Done' : 'Customize'));
    drawTray();
    const shown = state.widgets.filter((w) => editing || !w.hidden);
    fill(grid, shown.length ? shown.map((w) => frame(w, state.widgets.indexOf(w)))
      : h('div', { class: 'muted-box soft empty' }, h('p', {}, 'Your dashboard is empty.'),
        h('button', { class: 'btn primary', onclick: () => { editing = true; draw(); } }, icon('add'), 'Add widgets')));
  }

  draw();
  // planner changes from notifications or other pages show up when coming back; refresh once a minute
  const refresh = setInterval(() => { if (!editing && !document.querySelector('dialog[open], .dialog')) reload(); }, 60000);
  return () => { clearInterval(timer); clearInterval(refresh); };
}
