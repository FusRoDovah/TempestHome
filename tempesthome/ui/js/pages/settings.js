// Settings (spec section 20). Only settings that work are shown.

import { call } from '../api.js';
import { attempt, confirmDialog, fill, h, icon, segmented, switchButton, toast } from '../dom.js';
import { formatDate, formatTime } from '../format.js';
import { applyTheme } from '../theme.js';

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
    return h('div', { class: 'stack', style: { gap: '6px' } }, h('div', { class: 'spread' }, h('span', {}, label), control), hint && h('p', { class: 'mono faint' }, hint));
  }

  const on = (id) => boot.modules.some((m) => m.id === id && m.enabled);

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
      section('Startup & taskbar', 'rocket_launch',
        line('Keep running in the taskbar when the window is closed', switchButton(s.keep_in_tray, '', (v) => set('keep_in_tray', v)),
          'The TempestHome icon next to the clock opens any installed Tempest app with a right-click.'),
        line('Start with Windows', switchButton(boot.autostart.on, '', async (v) => {
          const on = await attempt(() => call('set_autostart', { on: v }));
          if (on !== undefined) { boot.autostart.on = on; draw(); toast(on ? 'TempestHome starts with Windows.' : 'TempestHome no longer starts with Windows.'); }
        }, !boot.autostart.possible), boot.autostart.possible ? 'Starts quietly in the taskbar.' : 'Available in the installed program, not when run from source.')),
      section('Appearance', 'palette',
        line('Animated theme backgrounds', switchButton(s.motion, '', (v) => set('motion', v)), 'Windows’ “reduce motion” setting also stops them.'),
        h('a', { class: 'btn', href: '#/themes' }, icon('palette'), 'Open Theme Manager')),
      on('finance') && section('Finance', 'account_balance_wallet',
        line('Currency', h('select', { 'aria-label': 'Currency', onchange: (e) => set('currency', e.target.value) },
          CURRENCIES.map((c) => h('option', { value: c, selected: c === s.currency ? true : null }, c))), 'Only how amounts are shown. Nothing is converted.'),
        line('Hide amounts', switchButton(s.hide_amounts, '', (v) => set('hide_amounts', v)),
          'Shows dots instead of amounts on the dashboard and the Finance page, for example when others can see your screen.')),
      section('Integrations', 'hub',
        h('p', { class: 'soft' }, 'Tempest apps can share what you played, watched, read, downloaded or edited recently. TempestHome only reads what they share and never changes it. Switch off an app to stop showing its activity.'),
        INTEGRATIONS.map(([app, name, what]) => line(name, switchButton(s[`share_${app}`], '', (v) => set(`share_${app}`, v)), what))),
      section('Privacy & connections', 'shield',
        h('p', { class: 'soft' }, 'TempestHome needs no account and keeps everything on this computer.'),
        h('ul', { class: 'soft', style: { margin: 0, paddingLeft: '18px' } },
          h('li', {}, 'GitHub (github.com) — only when you check for, install or update Tempest apps.'),
          h('li', {}, 'No other connections. Fonts and icons are built in.'))),
      section('Data', 'folder',
        line('TempestHome data', h('button', { class: 'btn small', onclick: () => attempt(() => call('open_folder', { which: 'data' })) }, 'Open'), boot.folders.data),
        line('Installed Tempest apps', h('button', { class: 'btn small', onclick: () => attempt(() => call('open_folder', { which: 'programs' })) }, 'Open'), boot.folders.programs),
        line('Shared Tempest themes', h('button', { class: 'btn small', onclick: () => attempt(() => call('open_folder', { which: 'themes' })) }, 'Open'), boot.folders.themes),
        h('p', { class: 'mono faint' }, 'Safety copies of the database are made before every update of TempestHome.')),
      section('About', 'info',
        h('p', {}, `TempestHome ${boot.version} — the optional hub of the Tempest apps. Every Tempest app also works without it.`),
        h('p', { class: 'mono faint' }, 'Fonts: SIL Open Font License 1.1 / Ubuntu Font Licence 1.0. Icons: Material Symbols, Apache License 2.0.')));
  }
  draw();
  view.add(box);
  return null;
}
