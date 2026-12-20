// Shows the active Tempest theme, using the shared web adapter of the tempest-themes package.

import { call } from './api.js';

const host = () => document.getElementById('motif');
let listeners = [];

export function applyTheme(current, settings) {
  const result = window.TempestTheme.apply(current.theme, { motifSvg: current.motif, motifHost: host() });
  if (result.problems.length) console.warn('Theme problems', result.problems);
  document.documentElement.dataset.motion = settings && settings.motion === false ? 'off' : 'on';
}

export function onThemeChange(listener) {
  listeners.push(listener);
}

export function clearThemeListeners() {
  listeners = [];
}

// Python calls this when the shared theme config changed (in TempestHome or in any other Tempest app).
window.tempestThemeChanged = async () => {
  try {
    const current = await call('theme_current');
    applyTheme(current, window.tempestSettings);
    for (const listener of listeners) listener(current);
  } catch (problem) {
    console.warn(problem);
  }
};
