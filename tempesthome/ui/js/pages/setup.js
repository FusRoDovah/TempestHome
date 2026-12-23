// First-run setup (spec section 4): modules, preferences, theme. Everything can be skipped and changed later.

import { call } from '../api.js';
import { attempt, fill, h, icon, segmented } from '../dom.js';
import { changeProgramsFolder } from '../folders.js';
import { formatDate, formatTime } from '../format.js';
import { applyTheme } from '../theme.js';
import { themeCard } from './themes.js';

export async function setup(root, app, done) {
  const optional = app.boot.modules.filter((m) => !m.core);
  const state = {
    step: 0,
    modules: new Set(optional.filter((m) => m.available && m.default_on).map((m) => m.id)),
    date_format: app.boot.settings.date_format,
    time_format: app.boot.settings.time_format,
    theme: app.boot.theme.theme.id,
  };
  const themeState = await call('themes');
  const STEPS = ['Modules', 'Preferences', 'Theme'];

  async function finish() {
    const boot = await attempt(() => call('finish_setup', {
      modules: [...state.modules], theme: state.theme, date_format: state.date_format, time_format: state.time_format,
    }));
    if (boot) await done(boot);
  }

  async function preview(themeId) {
    state.theme = themeId;
    const details = await attempt(() => call('theme_details', { theme: themeId }));
    if (details) applyTheme({ theme: details.theme, motif: details.motif }, app.boot.settings);
    draw();
  }

  function moduleStep() {
    const available = optional.filter((m) => m.available);
    return [
      h('div', { class: 'grid four' }, optional.map((m) => {
        const on = state.modules.has(m.id);
        return h('button', {
          type: 'button', class: `module-card${on ? ' on' : ''}${m.available ? '' : ' planned'}`, disabled: !m.available,
          'aria-pressed': String(on),
          onclick: () => { on ? state.modules.delete(m.id) : state.modules.add(m.id); draw(); },
        },
        h('div', { class: 'top' }, icon(m.icon), m.available
          ? h('span', { class: `chip ${on ? 'fill' : 'soft'}` }, on ? 'ON' : 'OFF')
          : h('span', { class: 'chip faint' }, 'PLANNED')),
        h('h3', {}, m.name), h('p', { class: 'soft' }, m.description));
      })),
      available.length < optional.length && h('p', { class: 'mono faint' }, `${available.length} of ${optional.length} modules are built in this version. Planned modules arrive with later updates.`),
    ];
  }

  function preferenceStep() {
    const now = new Date();
    return [h('div', { class: 'card stack', style: { maxWidth: '640px' } },
      h('label', { class: 'field' }, h('span', {}, 'Date format'),
        segmented([['weekday-day-month', formatDate(now, { date_format: 'weekday-day-month' })],
          ['weekday-month-day', formatDate(now, { date_format: 'weekday-month-day' })],
          ['iso', formatDate(now, { date_format: 'iso' })]], state.date_format, (v) => { state.date_format = v; draw(); }, 'Date format')),
      h('label', { class: 'field' }, h('span', {}, 'Time format'),
        segmented([['24h', formatTime(now, { time_format: '24h' })], ['12h', formatTime(now, { time_format: '12h' })]],
          state.time_format, (v) => { state.time_format = v; draw(); }, 'Time format')),
      h('div', { class: 'stack', style: { gap: '4px' } }, h('span', { class: 'soft', style: { fontSize: '12px' } }, 'Where Tempest apps are installed'),
        h('div', { class: 'row' }, h('span', { class: 'mono grow clip', title: app.boot.folders.programs }, app.boot.folders.programs),
          app.boot.folders.programsChosen && h('button', { type: 'button', class: 'btn small ghost', onclick: () => moveApps(true) }, 'Use default'),
          h('button', { type: 'button', class: 'btn small', onclick: () => moveApps(false) }, 'Change…')),
        h('span', { class: 'mono faint' }, 'Apps you install from TempestHome go here. You can change it later in Settings.')),
      h('p', { class: 'soft' }, 'No account is needed. Everything stays on this computer.'))];
  }

  async function moveApps(useDefault) {
    const folders = await changeProgramsFolder(useDefault);
    if (folders) { app.boot.folders = folders; draw(); }
  }

  function themeStep() {
    return [
      h('p', { class: 'soft' }, 'This becomes the global Tempest theme. Every Tempest app that supports themes follows it, unless you give an app its own theme later.'),
      h('div', { class: 'theme-grid' }, themeState.themes.map((t) =>
        themeCard(t, { selected: t.id === state.theme, onpick: () => preview(t.id) }))),
    ];
  }

  function draw() {
    const body = [moduleStep, preferenceStep, themeStep][state.step]();
    const last = state.step === STEPS.length - 1;
    fill(root, h('div', { class: 'setup' },
      h('div', { class: 'setup-head' },
        h('div', { class: 'stack' },
          h('p', { class: 'mono accent' }, `STEP ${state.step + 1} / ${STEPS.length} · ${STEPS[state.step].toUpperCase()}`),
          h('h1', {}, state.step === 0 ? 'Welcome to TempestHome' : STEPS[state.step]),
          h('p', { class: 'soft' }, state.step === 0
            ? 'Choose which optional modules to activate. Unselected modules stay hidden, and standalone Tempest apps always work independently.'
            : state.step === 1 ? 'How TempestHome shows dates and times.' : 'Pick how TempestHome and your Tempest apps look.')),
        h('div', { class: 'stack', style: { alignItems: 'flex-end' } },
          h('div', { class: 'steps' }, STEPS.map((_, i) => h('span', { class: i <= state.step ? 'on' : '' }))),
          state.step === 0 && h('span', { class: 'chip fill' }, `${state.modules.size} / ${optional.length} ACTIVE`))),
      ...body,
      h('div', { class: 'setup-foot' },
        h('p', { class: 'mono faint' }, `Local storage: ${app.boot.folders.data} · Cloud sync: off`),
        h('div', { class: 'row' },
          h('button', { class: 'btn ghost', onclick: finish }, 'Skip setup'),
          state.step > 0 && h('button', { class: 'btn', onclick: () => { state.step -= 1; draw(); } }, icon('arrow_back'), 'Back'),
          h('button', { class: 'btn primary', onclick: () => { if (last) finish(); else { state.step += 1; draw(); } } },
            last ? 'Launch TempestHome' : 'Next', icon(last ? 'rocket_launch' : 'arrow_forward'))))));
  }
  draw();
}
