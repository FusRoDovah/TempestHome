// Frame of TempestHome: first-run setup, navigation, pages by address, theme.

import { call } from './api.js';
import { fill, h, icon, toast } from './dom.js';
import { applyTheme, clearThemeListeners, onThemeChange } from './theme.js';
import { checkHomeUpdate, homeUpdate, updateHome } from './update.js';
import { setup } from './pages/setup.js';
import { dashboard } from './pages/dashboard.js';
import { apps } from './pages/apps.js';
import { themes } from './pages/themes.js';
import { modules } from './pages/modules.js';
import { settings } from './pages/settings.js';
import { tasks } from './pages/tasks.js';
import { calendar } from './pages/calendar.js';
import { reminders } from './pages/reminders.js';
import { games } from './pages/games.js';
import { reading } from './pages/reading.js';
import { learning } from './pages/learning.js';
import { finance } from './pages/finance.js';
import { media } from './pages/media.js';
import { editing } from './pages/editing.js';
import { creator } from './pages/creator.js';
import { vrchat } from './pages/vrchat.js';

// A page gets a "view" to draw itself into and may return a function that cleans up.
const PAGES = { dashboard, apps, themes, modules, settings, tasks, calendar, reminders, games, reading, learning, finance, media, editing, creator, vrchat };
const TOOLS = [['themes', 'palette', 'Theme Manager'], ['modules', 'tune', 'Manage Modules'], ['settings', 'settings', 'Settings']];

export const app = { boot: null };
let cleanup = null;
let turn = 0;

/** A page of a switched-off module is not shown; the dashboard is shown instead. */
function allowed(name) {
  const owner = app.boot.modules.find((m) => m.nav.some((n) => n.page === name));
  return !owner || owner.enabled;
}

function navigation(active) {
  const entries = [];
  for (const module of app.boot.modules) {
    if (!module.enabled) continue;
    for (const nav of module.nav) entries.push([nav.page, nav.icon, nav.label]);
  }
  const link = ([page, symbol, label]) => h('a', { href: `#/${page}`, 'aria-current': page === active ? 'page' : null, title: label },
    icon(symbol), h('span', {}, label));
  document.getElementById('nav').replaceChildren(...entries.map(link));
  document.getElementById('nav-tools').replaceChildren(...TOOLS.map(link));
  const optional = app.boot.modules.filter((m) => !m.core);
  const on = optional.filter((m) => m.enabled).length;
  const update = homeUpdate.status;
  document.getElementById('update').replaceChildren(...(update?.update && update.possible
    ? [h('button', { type: 'button', class: 'update-hint', onclick: updateHome, title: `TempestHome ${update.latest.version} is available` },
      icon('upgrade'), h('span', {}, 'Update to ', h('strong', {}, update.latest.version)))]
    : []));
  document.getElementById('state').replaceChildren(
    h('div', {}, 'Active modules: ', h('strong', {}, `${on} / ${optional.length}`)),
    h('div', { class: 'faint' }, 'Local data · Sync off'));
}

function page() {
  const name = location.hash.replace(/^#\/?/, '').split(/[/?]/)[0];
  const wanted = PAGES[name] ? name : app.boot.settings.start_page;
  return PAGES[wanted] && allowed(wanted) ? wanted : 'dashboard';
}

export async function show() {
  const mine = ++turn;
  if (cleanup) { try { cleanup(); } catch { /* the old page is gone anyway */ } }
  cleanup = null;
  clearThemeListeners();
  const name = page();
  navigation(name === 'creator' ? 'themes' : name);
  const header = document.getElementById('header');
  const main = document.getElementById('main');
  fill(header);
  fill(main);
  const view = {
    current: () => mine === turn,
    header(title, subtitle, ...actions) {
      if (mine !== turn) return;
      fill(header, h('div', {}, h('h1', {}, title), subtitle && h('p', { class: 'mono soft' }, subtitle)),
        h('div', { class: 'actions' }, actions));
      document.title = `${title} – TempestHome`;
    },
    add(...nodes) { if (mine === turn) main.append(...nodes); },
    clear() { if (mine === turn) fill(main); },
    onTheme: onThemeChange,
    app,
    refresh: async () => { app.boot = await call('boot'); window.tempestSettings = app.boot.settings; navigation(page()); },
  };
  try {
    cleanup = (await PAGES[name](view)) || null;
  } catch (problem) {
    console.error(problem);
    if (mine === turn) fill(main, h('div', { class: 'card' }, h('h2', {}, 'This page could not be shown'), h('p', { class: 'soft' }, problem.message)));
  }
}

/** Icons are a font: load it before drawing, so no icon is ever missing. Never waits more than 3 s. */
function iconsReady() {
  const load = document.fonts.load('20px "Material Symbols Outlined"', 'home').catch(() => null);
  return Promise.race([load, new Promise((resolve) => setTimeout(resolve, 3000))]);
}

async function start() {
  try {
    [app.boot] = await Promise.all([call('boot'), iconsReady()]);
  } catch (problem) {
    document.body.append(h('div', { class: 'setup' }, h('h1', {}, 'TempestHome could not start'), h('p', {}, problem.message)));
    return;
  }
  window.tempestSettings = app.boot.settings;
  applyTheme(app.boot.theme, app.boot.settings);
  if (!app.boot.settings.setup_done) {
    document.getElementById('setup').hidden = false;
    await setup(document.getElementById('setup'), app, async (boot) => {
      app.boot = boot;
      window.tempestSettings = boot.settings;
      applyTheme(boot.theme, boot.settings);
      document.getElementById('setup').hidden = true;
      document.getElementById('shell').hidden = false;
      location.hash = '#/dashboard';
      await show();
      toast('TempestHome is ready.');
      afterStart();
    });
    return;
  }
  document.getElementById('shell').hidden = false;
  await show();
  afterStart();
}

/** After the first page: say how the last update went, and look for a new version (once, as Settings allow). */
function afterStart() {
  const note = app.boot.updateNote;
  if (note === 'updated') toast(`TempestHome was updated to ${app.boot.version}.`);
  if (note === 'failed') toast(`The update could not be installed, so TempestHome stays at ${app.boot.version}. The log file in the data folder has the details.`, true);
  homeUpdate.listeners.add(() => navigation(page()));
  checkHomeUpdate().then((status) => {
    if (status?.update && status.possible) toast(`TempestHome ${status.latest.version} is available. Update it from the side bar.`);
  });
}

// Python calls this when a reminder, task or appointment is due (the Windows notification is shown too).
window.tempestNotice = (item) => {
  const where = { reminder: '#/reminders', task: '#/tasks', event: '#/calendar' }[item.kind];
  toast(`${item.title} — ${item.text}`, false, where);
};

window.addEventListener('hashchange', () => { if (app.boot?.settings.setup_done) show(); });
start();
