// Settings (spec section 20). Only settings that work are shown.

import { call } from '../api.js';
import { attempt, confirmDialog, fill, h, icon, segmented, switchButton, toast } from '../dom.js';
import { changeProgramsFolder, moveHome } from '../folders.js';
import { formatDate, formatTime } from '../format.js';
import { applyTheme } from '../theme.js';
import { checkHomeUpdate, homeUpdate, updateButton } from '../update.js';

const START = [['dashboard', 'Dashboard'], ['tasks', 'Tasks'], ['calendar', 'Calendar'], ['reminders', 'Reminders'], ['apps', 'Applications'],
  ['themes', 'Theme Manager'], ['finance', 'Finance'], ['learning', 'Learning'], ['media', 'Music & Media'], ['reading', 'Reading'], ['games', 'Games'], ['editing', 'Editing']];
const PAGE_MODULE = { tasks: 'tasks', calendar: 'tasks', reminders: 'tasks', finance: 'finance', learning: 'learning', media: 'media', reading: 'reading', games: 'games', editing: 'editing' };
const CURRENCIES = ['EUR', 'USD', 'GBP', 'CHF', 'JPY', 'CAD', 'AUD', 'SEK', 'NOK', 'DKK', 'PLN', 'CZK'];
const INTEGRATIONS = [
  ['tempestplayer', 'TempestPlayer', 'Recently played music and videos (Music & Media).'],
  ['tempestwatch', 'TempestWatch', 'Shows and films you are watching (Music & Media).'],
  ['tempestdl', 'TempestDL', 'Recent downloads (Music & Media).'],
  ['tempestread', 'TempestRead', 'Books you are reading (Reading).'],
  ['tempestedit', 'TempestEdit', 'Recently edited files (Editing).'],
];

const PERMISSION = {
  'network:github': 'Connects to GitHub when you check for, install or update apps',
  'launch:tempest-apps': 'Starts installed Tempest apps',
  notifications: 'Shows Windows notifications',
  'read:tempestplayer': 'Reads what TempestPlayer shares', 'read:tempestdl': 'Reads what TempestDL shares',
  'read:tempestwatch': 'Reads what TempestWatch shares', 'read:tempestread': 'Reads what TempestRead shares',
  'read:tempestedit': 'Reads what TempestEdit shares',
  'launch:files': 'Opens files and folders you chose',
  'launch:games': 'Starts games you chose, after you confirmed each once',
};
const CREDITS = [
  ['Python', 'PSF License'], ['pywebview', 'BSD 3-Clause'], ['Bottle', 'MIT'], ['pythonnet, clr_loader', 'MIT'], ['proxy_tools', 'MIT'],
  ['cffi', 'MIT'], ['pycparser', 'BSD 3-Clause'], ['typing_extensions', 'PSF License'], ['Tempest Themes', 'GPL 3.0'],
  ['Material Symbols (icons)', 'Apache License 2.0'], ['Ubuntu (font)', 'Ubuntu Font Licence 1.0'],
  ['Space Grotesk, Space Mono, Inter, Atkinson Hyperlegible, Alegreya Sans, Cinzel, Orbitron, Exo 2, Bebas Neue, Bungee, Black Ops One, Pixelify Sans, Grenze, Almendra, IM Fell English SC (fonts)', 'SIL Open Font License 1.1'],
  ['PyInstaller (builds the program)', 'GPL 2.0 with bootloader exception'],
];

export async function settings(view) {
  const { boot } = view.app;
  const box = h('div', { class: 'grid two' });
  view.header('Settings', `TempestHome ${boot.version}`);

  async function set(key, value) {
    const next = await attempt(() => call('set_setting', { key, value }));
    if (next) {
      boot.settings = next;
      window.tempestSettings = next;
      if (key === 'motion') applyTheme(await call('theme_current'), next);
      draw();
    }
  }

  function section(title, symbol, ...children) {
    return h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon(symbol), title)), h('div', { class: 'stack' }, children));
  }

  function line(label, control, hint) {
    return h('div', { class: 'stack', style: { gap: '6px' } }, h('div', { class: 'spread setting-line' }, h('span', {}, label), control), hint && h('p', { class: 'mono faint' }, hint));
  }

  const on = (id) => boot.modules.some((m) => m.id === id && m.enabled);
  let shared = {};
  let copies = [];
  let about = null;
  let screens = [];

  async function loadShared() { shared = await call('activity').catch(() => ({})); draw(); }

  function status(app) {
    const x = shared[app];
    if (!x) return null;
    if (!x.installed && !x.shared) return h('span', { class: 'chip faint' }, 'Not installed');
    if (!x.enabled) return h('span', { class: 'chip faint' }, 'Off');
    if (x.shared) return h('span', { class: 'chip good', title: x.updatedAt ? `Updated ${x.updatedAt}` : '' }, 'Sharing');
    return h('span', { class: 'chip soft' }, 'Installed · not sharing yet');
  }

  function permissions() {
    const seen = new Map();
    for (const m of boot.modules.filter((x) => x.enabled)) {
      for (const p of m.permissions) {
        const text = PERMISSION[p] ?? p;
        seen.set(text, [...(seen.get(text) ?? []), m.name]);
      }
    }
    return [...seen].map(([text, by]) => [text, by.join(', ')]);
  }

  function updateText() {
    const u = homeUpdate.status;
    if (!u) return 'TempestHome updates itself from GitHub Releases, in its own folder.';
    if (u.update && !u.possible) return `${u.latest.version} is available. When run from source, update the checkout.`;
    if (u.update) return `${u.latest.version} is available (you have ${u.current}). TempestHome restarts once to update.`;
    return u.latest ? `${u.current} is the newest version.` : 'TempestHome updates itself from GitHub Releases, in its own folder.';
  }

  async function moveApps(useDefault) {
    const folders = await changeProgramsFolder(useDefault);
    if (folders) { boot.folders = folders; draw(); }
  }

  async function replace(method, title, text) {
    if (!await confirmDialog({ title, body: [h('p', { class: 'soft' }, text), h('p', { class: 'mono faint' }, 'A safety copy of the current data is made first.')], confirm: 'Choose file', danger: true })) return;
    const r = await attempt(() => call(method));
    if (!r) return;
    view.app.boot = r.boot;
    window.tempestSettings = r.boot.settings;
    toast(method === 'data_restore' ? 'The backup is restored.' : `${r.rows} entries imported.`);
    location.hash = '#/dashboard';
    location.reload();
  }

  function licenses() {
    confirmDialog({ title: 'Licenses & credits', confirm: 'Close', cancel: null, body: [
      h('p', { class: 'soft' }, 'TempestHome is free software: GNU General Public License 3.0. It uses these parts, each under its own license:'),
      h('table', { class: 'list' }, h('tbody', {}, CREDITS.map(([what, license]) => h('tr', {}, h('td', {}, what), h('td', { class: 'mono soft' }, license))))),
      h('p', { class: 'mono faint' }, 'Windows shows the interface with Microsoft Edge WebView2, which is part of Windows and not included.')] });
  }

  Promise.all([call('activity'), call('data_copies'), call('about')]).then(([a, c, b]) => { shared = a; copies = c; about = b; if (view.current()) draw(); }).catch(() => {});
  call('desktop_screens').then((list) => { screens = list; if (view.current()) draw(); }).catch(() => {});

  function draw() {
    const s = boot.settings;
    const now = new Date();
    fill(box,
      section('General', 'tune',
        line('Date format', segmented([['weekday-day-month', 'Day Month'], ['weekday-month-day', 'Month Day'], ['iso', 'ISO']], s.date_format, (v) => set('date_format', v), 'Date format'),
          formatDate(now, s)),
        line('Time format', segmented([['24h', '24-hour'], ['12h', '12-hour']], s.time_format, (v) => set('time_format', v), 'Time format'), formatTime(now, s)),
        line('Start page', h('select', { 'aria-label': 'Start page', onchange: (e) => set('start_page', e.target.value) },
          START.filter(([k]) => !PAGE_MODULE[k] || on(PAGE_MODULE[k]) || k === s.start_page)
            .map(([k, t]) => h('option', { value: k, selected: k === s.start_page ? true : null }, t))),
          'Pages of modules that are switched off open the dashboard instead.'),
        line('Week starts on', segmented([['monday', 'Monday'], ['sunday', 'Sunday']], s.week_start, (v) => set('week_start', v), 'Week starts on'))),
      section('Dashboard', 'dashboard',
        h('p', { class: 'soft' }, 'Add, remove, move, resize, hide and configure widgets with “Customize” on the dashboard. Layouts can be saved there too.'),
        h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/dashboard' }, icon('dashboard_customize'), 'Go to the dashboard'),
          h('button', { class: 'btn', onclick: async () => {
            if (!await confirmDialog({ title: 'Reset the dashboard?', body: h('p', { class: 'soft' }, 'The default widgets of your modules are placed again. Saved layouts stay.'), confirm: 'Reset' })) return;
            if (await attempt(() => call('layout_apply', { layout: 'default' }))) toast('The dashboard has its default layout again.');
          } }, icon('restart_alt'), 'Reset to default'))),
      section('Desktop', 'desktop_windows',
        line('TempestHome as the desktop', switchButton(s.desktop_mode, '', (v) => set('desktop_mode', v)),
          'TempestHome fills the screen behind all your windows, without a frame or taskbar button. Show the desktop (Win+D) or click the TempestHome icon next to the clock to get to it. Desktop icons on that screen are covered.'),
        s.desktop_mode && screens.length > 1 && line('Screen', h('select', { 'aria-label': 'Screen', onchange: (e) => set('desktop_screen', Number(e.target.value)) },
          screens.map((x) => h('option', { value: x.index, selected: x.index === s.desktop_screen ? true : null }, x.name))))),
      section('Startup & taskbar', 'rocket_launch',
        line('Keep running in the taskbar when the window is closed', switchButton(s.keep_in_tray, '', (v) => set('keep_in_tray', v)),
          'The TempestHome icon next to the clock opens any installed Tempest app with a right-click.'),
        line('Start with Windows', switchButton(boot.autostart.on, '', async (v) => {
          const on = await attempt(() => call('set_autostart', { on: v }));
          if (on !== undefined) { boot.autostart.on = on; draw(); toast(on ? 'TempestHome starts with Windows.' : 'TempestHome no longer starts with Windows.'); }
        }, !boot.autostart.possible), boot.autostart.possible ? 'Starts quietly in the taskbar.' : 'Available in the installed program, not when run from source.'),
        line('Show in the Start menu and Windows search', switchButton(s.start_menu, '', (v) => set('start_menu', v)),
          'TempestHome and the Tempest apps it installed. Switch this off before deleting TempestHome by hand, so that no entries stay behind.')),
      section('Appearance', 'palette',
        line('Animated theme backgrounds', switchButton(s.motion, '', (v) => set('motion', v)), 'Windows’ “reduce motion” setting also stops them.'),
        h('a', { class: 'btn', href: '#/themes' }, icon('palette'), 'Open Theme Manager')),
      on('finance') && section('Finance', 'account_balance_wallet',
        line('Currency', h('select', { 'aria-label': 'Currency', onchange: (e) => set('currency', e.target.value) },
          CURRENCIES.map((c) => h('option', { value: c, selected: c === s.currency ? true : null }, c))), 'Only how amounts are shown. Nothing is converted.'),
        line('Hide amounts', switchButton(s.hide_amounts, '', (v) => set('hide_amounts', v)),
          'Shows dots instead of amounts on the dashboard and the Finance page, for example when others can see your screen.')),
      on('tasks') && section('Notifications', 'notifications',
        line('Reminders', switchButton(s.notify_reminders, '', (v) => set('notify_reminders', v))),
        line('Tasks with a due time', switchButton(s.notify_tasks, '', (v) => set('notify_tasks', v))),
        line('Appointments', switchButton(s.notify_events, '', (v) => set('notify_events', v))),
        line('Before appointments', h('select', { 'aria-label': 'Minutes before appointments', onchange: (e) => set('event_lead', Number(e.target.value)) },
          [0, 5, 10, 15, 30, 60].map((m) => h('option', { value: m, selected: m === s.event_lead ? true : null }, m ? `${m} min` : 'At the start')))),
        h('div', { class: 'row' }, h('button', { class: 'btn small', onclick: async () => {
          const shown = await attempt(() => call('notification_test'));
          if (shown === false) toast('Notifications are not available here. Due items still appear in TempestHome.', true);
        } }, icon('notifications_active'), 'Send a test notification')),
        h('p', { class: 'mono faint' }, 'Shown as Windows notifications while TempestHome runs, also in the taskbar. Windows’ own notification settings and Focus assist decide whether they appear. Without notifications everything still works inside TempestHome.')),
      section('Integrations', 'hub',
        h('p', { class: 'soft' }, 'Tempest apps can share what you played, watched, read, downloaded or edited recently. TempestHome only reads what they share and never changes it. Switch off an app to stop reading its activity.'),
        INTEGRATIONS.map(([app, name, what]) => line(h('span', { class: 'row', style: { gap: '8px' } }, name, status(app)),
          switchButton(s[`share_${app}`], '', (v) => set(`share_${app}`, v).then(loadShared)), what)),
        h('a', { class: 'btn small', href: '#/apps', style: { alignSelf: 'flex-start' } }, icon('apps'), 'Tempest apps')),
      section('Privacy & connections', 'shield',
        h('p', { class: 'soft' }, 'TempestHome needs no account. Everything stays in its data folder on this computer.'),
        h('h3', {}, 'Connections'),
        h('ul', { class: 'soft plain-list' },
          h('li', {}, `GitHub (github.com) — when you check for, install or update Tempest apps${boot.settings.update_check ? ', and once at every start to see whether TempestHome has a new version (switch this off under About)' : ''}.`),
          h('li', {}, 'Web links you open from shortcuts or Learning open in your normal browser.'),
          h('li', {}, 'Nothing else. Fonts and icons are built in; nothing is sent anywhere.')),
        h('h3', {}, 'What switched-on modules may do'),
        h('ul', { class: 'soft plain-list' }, permissions().map(([text, by]) => h('li', {}, text, h('span', { class: 'mono faint' }, ` — ${by}`)))),
        h('a', { class: 'btn small', href: '#/modules', style: { alignSelf: 'flex-start' } }, icon('tune'), 'Manage modules')),
      section('Data', 'folder',
        h('p', { class: 'soft' }, 'A backup holds all of TempestHome’s data and pictures in one file. An export is a readable JSON file of the data, without pictures.'),
        h('div', { class: 'row' },
          h('button', { class: 'btn small primary', onclick: async () => { const r = await attempt(() => call('data_backup')); if (r) toast(`Backup saved: ${r.file}`); } }, icon('backup'), 'Back up'),
          h('button', { class: 'btn small', onclick: () => replace('data_restore', 'Restore a backup?', 'All current data is replaced by the backup you choose next.') }, icon('settings_backup_restore'), 'Restore'),
          h('button', { class: 'btn small', onclick: async () => { const r = await attempt(() => call('data_export')); if (r) toast(`${r.rows} entries exported to ${r.file}`); } }, icon('download'), 'Export'),
          h('button', { class: 'btn small', onclick: () => replace('data_import', 'Import an export?', 'All current data is replaced by the export you choose next. Pictures are kept.') }, icon('upload'), 'Import')),
        h('p', { class: 'mono faint' }, `Before every restore, import and update a safety copy is made automatically (the newest 12 are kept${copies.length ? `, newest from ${copies[0].at.replace('T', ' ')}` : ''}).`),
        line('TempestHome data', h('button', { class: 'btn small', onclick: () => attempt(() => call('open_folder', { which: 'data' })) }, 'Open'), boot.folders.data),
        line('Installed Tempest apps', h('div', { class: 'row' },
          boot.folders.programsChosen && h('button', { class: 'btn small ghost', onclick: () => moveApps(true), title: boot.folders.programsDefault }, 'Use default'),
          h('button', { class: 'btn small', onclick: () => moveApps(false) }, 'Change…'),
          h('button', { class: 'btn small', onclick: () => attempt(() => call('open_folder', { which: 'programs' })) }, 'Open')),
        `${boot.folders.programs} · Tempest apps and vrc-get that TempestHome installs go here. Changing it moves them.`),
        boot.folders.home
          ? line('TempestHome program', h('div', { class: 'row' },
            !boot.folders.homeWithApps && h('button', { class: 'btn small ghost', onclick: () => moveHome(true), title: `Into ${boot.folders.programs}` }, 'Move to the apps'),
            h('button', { class: 'btn small', onclick: () => moveHome(false) }, 'Move…'),
            h('button', { class: 'btn small', onclick: () => attempt(() => call('open_folder', { which: 'home' })) }, 'Open')),
          `${boot.folders.home} · Moving it restarts TempestHome from the new folder.`)
          : line('TempestHome program', h('span', { class: 'mono faint' }, 'Run from source')),
        line('Shared Tempest themes', h('button', { class: 'btn small', onclick: () => attempt(() => call('open_folder', { which: 'themes' })) }, 'Open'), boot.folders.themes)),
      section('About', 'info',
        h('p', {}, `TempestHome ${boot.version} — the optional hub of the Tempest apps. Every Tempest app also works without it.`),
        about && h('p', { class: 'mono faint' }, `Data version ${about.schema} · Python ${about.python} · pywebview ${about.pywebview ?? '–'} · tempest-themes ${about.tempest_themes ?? '–'}`),
        line('Updates', h('div', { class: 'row' },
          updateButton(),
          h('button', { class: 'btn small', onclick: async () => {
            const found = await checkHomeUpdate(true);
            if (found && !found.update) toast(`TempestHome ${found.current} is the newest version.`);
          } }, icon('sync'), 'Check now')), updateText()),
        line('Look for updates at the start', switchButton(s.update_check, '', (v) => set('update_check', v)),
          'Asks GitHub once when TempestHome starts and shows in the side bar when a new version is there. Updating always waits for you.'),
        line('Language', h('span', { class: 'soft' }, 'English'), 'More languages may come later.'),
        h('p', { class: 'soft' }, 'Free software under the GNU General Public License 3.0. Made for the Tempest apps.'),
        h('div', { class: 'row' }, h('button', { class: 'btn small', onclick: licenses }, icon('gavel'), 'Licenses & credits'))));
  }
  draw();
  view.add(box);
  homeUpdate.listeners.add(draw);
  return () => homeUpdate.listeners.delete(draw);
}
