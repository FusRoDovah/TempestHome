// The home dashboard. Shows only widgets of enabled modules, and only real data.

import { call } from '../api.js';
import { attempt, h, icon, toast } from '../dom.js';
import { formatDate, formatTime, greeting } from '../format.js';

export async function dashboard(view) {
  const { boot } = view.app;
  const settings = boot.settings;
  const enabled = (id) => boot.modules.some((m) => m.id === id && m.enabled);
  const appsOn = enabled('applications');
  const [apps, themes] = await Promise.all([appsOn ? call('apps') : [], call('themes')]);
  if (!view.current()) return null;

  const now = new Date();
  const installed = apps.filter((a) => a.installed);
  const subtitle = [formatDate(now, settings),
    appsOn && `${installed.length} Tempest app${installed.length === 1 ? '' : 's'} installed`,
    `Theme: ${themes.themes.find((t) => t.id === themes.global)?.name ?? themes.global}`].filter(Boolean).join(' · ');
  view.header('Personal Dashboard', subtitle,
    h('a', { class: 'btn', href: '#/modules' }, icon('tune'), 'Manage Modules'));

  // welcome and clock
  const clock = h('div', { class: 'clock', 'aria-live': 'off' }, formatTime(now, settings));
  const dateLine = h('p', { class: 'soft' }, formatDate(now, settings));
  const hello = h('h2', {}, `${greeting(now)}.`);
  const timer = setInterval(() => {
    const t = new Date();
    clock.textContent = formatTime(t, settings);
    dateLine.textContent = formatDate(t, settings);
    hello.textContent = `${greeting(t)}.`;
  }, 1000);
  view.add(h('section', { class: 'card hero', 'aria-label': 'Welcome' },
    h('div', { class: 'stack' }, hello, dateLine,
      h('p', { class: 'mono faint' }, 'Everything here is stored on this computer.')), clock));

  // Tempest apps
  if (appsOn) {
    const tile = (a) => a.installed
      ? h('button', { type: 'button', class: 'app-tile', title: `Open ${a.name}`,
          onclick: () => attempt(async () => { await call('app_launch', { app: a.id }); toast(`${a.name} is starting.`); }) },
        icon(a.icon), h('div', {}, h('strong', {}, a.name), h('div', { class: 'mono soft' }, a.version ? `v${a.version}` : 'Installed')))
      : h('a', { class: 'app-tile off', href: '#/apps', title: `Install ${a.name}` },
        icon(a.icon), h('div', {}, h('strong', {}, a.name), h('div', { class: 'mono faint' }, 'Not installed')));
    view.add(h('section', { class: 'card', 'aria-labelledby': 'apps-heading' },
      h('div', { class: 'card-head' }, h('h2', { id: 'apps-heading' }, icon('apps'), 'Tempest Ecosystem Shortcuts'),
        h('a', { class: 'btn small', href: '#/apps' }, 'Manage apps')),
      h('div', { class: 'app-tiles' }, apps.map(tile)),
      h('p', { class: 'mono faint', style: { marginTop: '12px' } }, 'Tip: right-click the TempestHome icon in the taskbar to open any installed Tempest app.')));
  }

  // theme and modules
  const current = themes.themes.find((t) => t.id === themes.global);
  const optional = boot.modules.filter((m) => !m.core);
  view.add(h('div', { class: 'grid two' },
    h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h2', {}, icon('palette'), 'Appearance'), h('a', { class: 'btn small', href: '#/themes' }, 'Theme Manager')),
      h('div', { class: 'stack' },
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Global theme'), h('strong', {}, current?.name ?? themes.global)),
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Mode'), h('span', {}, { 'global-with-overrides': 'Global with overrides', global: 'Global', individual: 'Individual' }[themes.mode])),
        h('div', { class: 'spread' }, h('span', { class: 'soft' }, 'Apps with their own theme'),
          h('span', {}, String(themes.apps.filter((a) => !a.follows && a.reason !== 'app-default').length))))),
    h('section', { class: 'card' },
      h('div', { class: 'card-head' }, h('h2', {}, icon('widgets'), 'Modules'), h('a', { class: 'btn small', href: '#/modules' }, 'Configure')),
      h('div', { class: 'row' }, optional.map((m) => h('span', { class: m.enabled ? 'chip fill' : 'chip faint', title: m.available ? '' : 'Planned' },
        icon(m.icon), m.name))))));

  return () => clearInterval(timer);
}
