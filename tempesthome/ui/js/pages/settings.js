// Settings (spec section 20). Only settings that work are shown.

import { call } from '../api.js';
import { attempt, h, icon, segmented, switchButton, toast } from '../dom.js';
import { formatDate, formatTime } from '../format.js';
import { applyTheme } from '../theme.js';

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

  function draw() {
    const s = boot.settings;
    const now = new Date();
    box.replaceChildren(
      section('General', 'tune',
        line('Date format', segmented([['weekday-day-month', 'Day Month'], ['weekday-month-day', 'Month Day'], ['iso', 'ISO']], s.date_format, (v) => set('date_format', v), 'Date format'),
          formatDate(now, s)),
        line('Time format', segmented([['24h', '24-hour'], ['12h', '12-hour']], s.time_format, (v) => set('time_format', v), 'Time format'), formatTime(now, s)),
        line('Start page', h('select', { 'aria-label': 'Start page', onchange: (e) => set('start_page', e.target.value) },
          [['dashboard', 'Dashboard'], ['tasks', 'Tasks'], ['calendar', 'Calendar'], ['reminders', 'Reminders'], ['apps', 'Applications'], ['themes', 'Theme Manager']]
            .map(([k, t]) => h('option', { value: k, selected: k === s.start_page ? true : null }, t))),
          'Pages of modules that are switched off open the dashboard instead.'),
        line('Week starts on', segmented([['monday', 'Monday'], ['sunday', 'Sunday']], s.week_start, (v) => set('week_start', v), 'Week starts on'))),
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
