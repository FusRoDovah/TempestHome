// The Theme Creator (spec section 23). Edits exactly what the shared Tempest theme format can hold:
// 19 colors (with transparency), light or dark, roundness, border width, heading and body fonts, and
// background art from an existing theme. The preview is drawn in its own box with its own variables,
// so nothing here changes the theme TempestHome or any other app is using until the theme is saved
// and chosen. Built-in themes are never changed: saving one gives a copy.

import { call } from '../api.js';
import { attempt, confirmDialog, field, fill, formDialog, h, icon, inputOf, select, switchButton, textArea, toast } from '../dom.js';
import { progressBar } from '../library.js';
import { applyDialog, pickStitch, stitchNotes } from './themes.js';

const GROUPS = [
  ['Backgrounds', ['background', 'surfaceLowest', 'surfaceLow']],
  ['Surfaces', ['surface', 'surfaceHigh', 'surfaceHighest']],
  ['Text', ['onSurface', 'onSurfaceVariant', 'outline']],
  ['Accents & buttons', ['primary', 'onPrimary', 'secondary', 'onSecondary', 'accent']],
  ['Lines', ['border']],
  ['States', ['success', 'warning', 'danger', 'onDanger']],
];
const LABEL = {
  background: 'Main background', surfaceLowest: 'Deepest background', surfaceLow: 'Secondary background, inputs',
  surface: 'Cards and panels', surfaceHigh: 'Raised: buttons, menus', surfaceHighest: 'Highest: hover states',
  onSurface: 'Main text', onSurfaceVariant: 'Secondary text', outline: 'Muted text, icons, dividers',
  primary: 'Primary accent: buttons, links, focus, selection', onPrimary: 'Text on primary', secondary: 'Secondary accent',
  onSecondary: 'Text on secondary', accent: 'Highlights', border: 'Borders', success: 'Success', warning: 'Warning',
  danger: 'Errors', onDanger: 'Text on error buttons',
};
const TABS = [['theme', 'Theme'], ['colors', 'Colors'], ['shape', 'Shape & fonts'], ['art', 'Background'], ['checks', 'Checks'], ['advanced', 'Advanced']];
const TEMPLATES = [['home', 'Dashboard'], ['forms', 'Forms & dialog'], ['lists', 'Lists & tables'], ['notify', 'Notifications']];
const CAPS = { colors: 'colors', typography: 'fonts', shape: 'shapes', motif: 'background art', transparency: 'transparency' };

// ---- colors -------------------------------------------------------------------------------------
const HEX = /^#([0-9a-f]{6}|[0-9a-f]{8})$/i;
function parse(hex) {
  const v = hex.slice(1);
  return { r: parseInt(v.slice(0, 2), 16), g: parseInt(v.slice(2, 4), 16), b: parseInt(v.slice(4, 6), 16), a: v.length === 8 ? parseInt(v.slice(6, 8), 16) / 255 : 1 };
}
const two = (n) => Math.round(Math.max(0, Math.min(255, n))).toString(16).padStart(2, '0').toUpperCase();
function toHex({ r, g, b, a = 1 }) { return `#${two(r)}${two(g)}${two(b)}${a >= 1 ? '' : two(a * 255)}`; }
function toHsl({ r, g, b }) {
  const [R, G, B] = [r / 255, g / 255, b / 255];
  const max = Math.max(R, G, B); const min = Math.min(R, G, B); const l = (max + min) / 2;
  if (max === min) return { h: 0, s: 0, l: Math.round(l * 100) };
  const d = max - min; const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  const hue = max === R ? (G - B) / d + (G < B ? 6 : 0) : max === G ? (B - R) / d + 2 : (R - G) / d + 4;
  return { h: Math.round(hue * 60), s: Math.round(s * 100), l: Math.round(l * 100) };
}
function fromHsl({ h: hue, s, l }) {
  const S = s / 100; const L = l / 100; const k = (n) => (n + hue / 30) % 12;
  const f = (n) => L - S * Math.min(L, 1 - L) * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1));
  return { r: f(0) * 255, g: f(8) * 255, b: f(4) * 255 };
}
const over = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
function lum(c) { const lin = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b); }
function contrast(a, b) { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); }

/** A color close to fg that reaches the minimum contrast on the (opaque) background, or null. */
function suggestion(fgHex, backHex, minimum, pageHex, mode) {
  const page = over(parse(pageHex), mode === 'dark' ? { r: 0, g: 0, b: 0, a: 1 } : { r: 255, g: 255, b: 255, a: 1 });
  const back = over(parse(backHex), page);
  const fg = parse(fgHex);
  const hsl = toHsl(fg);
  let best = null;
  for (const dir of [1, -1]) {
    for (let l = hsl.l; l >= 0 && l <= 100; l += dir) {
      const c = { ...fromHsl({ ...hsl, l }), a: fg.a };
      const ratio = contrast(over(c, back), back);
      if (ratio >= minimum + 0.15) { if (!best || Math.abs(l - hsl.l) < best.step) best = { hex: toHex(c), ratio, step: Math.abs(l - hsl.l) }; break; }
    }
  }
  return best;
}

const clone = (x) => JSON.parse(JSON.stringify(x));

export async function creator(view) {
  const asked = view.app.creatorStart;
  const start = asked ?? { theme: 'default', copy: true };
  view.app.creatorStart = null;
  let draft = view.app.creatorDraft;
  const info = await call('theme_creator');
  if (!view.current()) return null;
  if (draft && asked) {
    const keep = await confirmDialog({ title: 'Continue your unsaved theme?',
      body: h('p', { class: 'soft' }, `“${draft.work.theme.name}” has changes that are not saved. Continue with it, or discard them and open the theme you chose?`),
      confirm: `Continue “${draft.work.theme.name}”`, cancel: 'Discard changes' });
    if (!keep) draft = null;
    if (!view.current()) return null;
  }

  const motifs = new Map();   // key -> svg text: "theme:<id>" or "saved:<version>"
  async function motifText(key) {
    if (!key) return null;
    if (!motifs.has(key) && key.startsWith('theme:')) motifs.set(key, (await call('theme_details', { theme: key.slice(6) })).motif);
    return motifs.get(key) ?? null;
  }

  // the working state: what undo/redo and reset handle
  let work = null;            // { theme, motif: key or null }
  let stitchCount = 0;
  /** The background art of a Stitch design as { key, motif } (its SVG goes to motifs), or null. */
  function stitchArt(variant) {
    if (!variant.motif?.svg) return null;
    const key = `stitch:${Date.now()}-${++stitchCount}`;
    motifs.set(key, variant.motif.svg);
    return { key, motif: { file: 'motif.svg', label: variant.motif.label, opacity: variant.motif.opacity } };
  }
  let origin = null;          // where editing started (reset to start)
  let saved = null;           // the last saved state, when the theme exists as a custom theme
  let past = []; let future = [];
  let pending = null;         // snapshot before a continuous change (slider drag)
  let report = { problem: null, contrast: [] };
  let ui = { tab: 'colors', template: 'home', app: 'tempesthome', open: null };
  let palettes = info.palettes;
  let history = [];

  const snap = () => JSON.stringify(work);
  const isCustom = () => !!saved;    // saving updates this theme; otherwise a new theme is made

  async function load(theme, motifKey, { asCopy, from }) {
    const data = clone(theme);
    delete data.$schema; delete data.builtIn;
    if (asCopy) data.name = data.name.startsWith('My ') ? data.name : `My ${data.name}`.slice(0, 64);
    work = { theme: data, motif: data.motif ? motifKey : null, copy: !!asCopy };
    if (work.motif) await motifText(work.motif);
    origin = snap();
    saved = asCopy ? null : origin;
    past = []; future = [];
    history = !asCopy && from ? await call('theme_history', { theme: from }).catch(() => []) : [];
  }

  if (draft) {
    work = draft.work; origin = draft.origin; saved = draft.saved; past = draft.past; future = draft.future; history = draft.history ?? [];
    for (const [k, v] of draft.motifs) motifs.set(k, v);
  } else if (start.stitch) {
    const { name, variant } = start.stitch;
    const art = stitchArt(variant);
    await load({ schemaVersion: 1, id: 'stitch', name, version: '1.0.0', author: '', mode: variant.mode,
      colors: variant.colors, shape: variant.shape, typography: variant.typography, ...(art ? { motif: art.motif } : {}) }, art?.key ?? null, { asCopy: false });
    saved = null;
    origin = snap();
  } else if (start.preset) {
    const p = info.presets.find((x) => x.id === start.preset);
    await load({ schemaVersion: 1, id: p.id, name: `My ${p.name}`, version: '1.0.0', author: '', mode: p.mode, colors: p.colors, shape: p.shape, typography: p.typography }, null, { asCopy: false });
    saved = null;
  } else {
    const src = await call('theme_details', { theme: start.theme });
    motifs.set(`theme:${start.theme}`, src.motif);
    await load(src.theme, `theme:${start.theme}`, { asCopy: start.copy || src.theme.builtIn, from: start.theme });
  }
  if (!view.current()) return null;
  view.app.creatorDraft = null;

  // ---- layout ---------------------------------------------------------------------------------
  const tools = h('div', { class: 'row' });
  view.header('Theme Creator', 'Changes show only in the preview until you save', tools);
  const tabs = h('div', { class: 'segmented creator-tabs', role: 'tablist', 'aria-label': 'Parts of the theme' });
  const panel = h('div', { class: 'stack creator-panel' });
  const previewBar = h('div', { class: 'row' });
  const previewNote = h('p', { class: 'mono faint' });
  const motifLayer = h('div', { class: 'pv-motif', 'aria-hidden': 'true' });
  const stage = h('div', { class: 'pv-stage' });
  const frame = h('div', { class: 'pv-frame', role: 'img', 'aria-label': 'Preview of the theme' }, motifLayer, stage);
  view.add(h('div', { class: 'creator' },
    h('section', { class: 'card creator-editor' }, tabs, panel),
    h('section', { class: 'card creator-preview' }, previewBar, frame, previewNote)));

  // ---- changes ----------------------------------------------------------------------------------
  function begin() { if (pending === null) pending = snap(); }
  function end() {
    if (pending !== null && pending !== snap()) { past.push(pending); if (past.length > 200) past.shift(); future = []; }
    pending = null;
    drawTools();
  }
  function change(mutate, { live = false } = {}) {
    begin();
    mutate(work.theme);
    if (!live) end();
    refresh();
  }
  function restore(state) { work = JSON.parse(state); refresh(); drawPanel(); drawTools(); }
  function undo() { if (!past.length) return; future.push(snap()); restore(past.pop()); }
  function redo() { if (!future.length) return; past.push(snap()); restore(future.pop()); }
  function replaceAll(state, message) { begin(); work = JSON.parse(state); end(); refresh(); drawPanel(); if (message) toast(message); }

  let checkTimer = null;
  function refresh() {
    drawPreview();
    clearTimeout(checkTimer);
    checkTimer = setTimeout(async () => {
      try { report = await call('theme_check', { theme: work.theme }); } catch { return; }
      drawTabs(); drawTools();
      if (ui.tab === 'checks') drawPanel();
    }, 200);
  }

  // ---- header tools --------------------------------------------------------------------------------
  async function save(copy) {
    const motifKey = work.motif;
    const payload = { theme: work.theme, copy: copy || work.copy || !isCustom() };
    if (motifKey?.startsWith('theme:')) payload.motif_from = motifKey.slice(6);
    else if (motifKey) payload.motif_svg = motifs.get(motifKey);
    const result = await attempt(() => call('theme_save', payload));
    if (!result) return;
    motifs.set(`theme:${result.saved.id}`, result.motif);
    work = { theme: clone(result.theme), motif: result.theme.motif ? `theme:${result.saved.id}` : null, copy: false };
    delete work.theme.builtIn; delete work.theme.$schema;
    saved = snap(); origin = origin ?? saved;
    history = await call('theme_history', { theme: result.saved.id }).catch(() => []);
    drawAll();
    toast(`Saved “${result.saved.name}” (v${result.saved.version}). Nothing changed yet; “Use…” applies it.`);
  }

  function drawTools() {
    const dirty = saved !== snap();
    const failing = report.contrast.filter((c) => !c.ok).length;
    fill(tools,
      h('button', { class: 'btn ghost icon-only', title: 'Undo (Ctrl+Z)', 'aria-label': 'Undo', disabled: past.length ? null : true, onclick: undo }, icon('undo')),
      h('button', { class: 'btn ghost icon-only', title: 'Redo (Ctrl+Y)', 'aria-label': 'Redo', disabled: future.length ? null : true, onclick: redo }, icon('redo')),
      failing > 0 && h('button', { class: 'chip warm', type: 'button', onclick: () => { ui.tab = 'checks'; drawTabs(); drawPanel(); } }, icon('warning'), `${failing} hard to read`),
      isCustom() && h('button', { class: 'btn', onclick: () => save(true) }, icon('content_copy'), 'Save a copy'),
      isCustom() && h('button', { class: 'btn', disabled: dirty ? true : null, title: dirty ? 'Save your changes first' : 'Use this theme for TempestHome, one app or every app',
        onclick: async () => { if (await applyDialog(work.theme.id)) toast(`“${work.theme.name}” is in use.`); } }, icon('check'), 'Use…'),
      h('button', { class: 'btn primary', disabled: report.problem || (!dirty && isCustom()) ? true : null, title: report.problem ?? '', onclick: () => save(false) },
        icon('save'), isCustom() ? (dirty ? 'Save' : 'Saved') : 'Save as new theme'));
  }

  function drawTabs() {
    const failing = report.contrast.filter((c) => !c.ok).length;
    fill(tabs, TABS.map(([k, name]) => h('button', { type: 'button', role: 'tab', 'aria-selected': String(ui.tab === k), 'aria-pressed': String(ui.tab === k),
      onclick: () => { ui.tab = k; drawTabs(); drawPanel(); } }, name,
    k === 'checks' && (report.problem || failing) ? h('span', { class: 'mono bad' }, ` ${report.problem ? '!' : failing}`) : '')));
  }

  // ---- panels ---------------------------------------------------------------------------------
  let clipboard = null;

  function colorRow(key) {
    const t = work.theme;
    const startColor = JSON.parse(origin).theme.colors[key];
    const swatch = h('span', { class: 'swatch-fill' });
    const picker = inputOf('color', t.colors[key].slice(0, 7), { 'aria-label': `${LABEL[key]}: color` });
    const hex = inputOf('text', t.colors[key], { class: 'mono hex', maxlength: 9, spellcheck: 'false', 'aria-label': `${LABEL[key]}: hex value` });
    const alpha = inputOf('number', Math.round(parse(t.colors[key]).a * 100), { min: 0, max: 100, class: 'mono alpha', 'aria-label': `${LABEL[key]}: opacity in percent`, title: 'Opacity %' });
    const resetBtn = h('button', { class: 'btn ghost icon-only', title: 'Reset to the start value', 'aria-label': `Reset ${LABEL[key]}`, onclick: () => set(startColor) }, icon('restart_alt'));
    const details = h('div', { class: 'color-details' });
    const row = h('div', { class: 'color-row' });

    function show() {
      const c = t.colors[key];
      swatch.style.background = c;
      if (document.activeElement !== hex) hex.value = c;
      if (document.activeElement !== picker) picker.value = c.slice(0, 7);
      if (document.activeElement !== alpha) alpha.value = Math.round(parse(c).a * 100);
      hex.classList.toggle('invalid', false);
      resetBtn.hidden = c === startColor;
      if (ui.open === key) drawDetails();
    }
    function set(value, live = false) {
      if (!HEX.test(value)) return;
      change((th) => { th.colors[key] = value.toUpperCase(); }, { live });
      show();
    }
    function drawDetails() {
      const c = parse(t.colors[key]);
      const hsl = toHsl(c);
      const num = (label, value, max, apply) => h('label', { class: 'num' }, h('span', { class: 'mono faint' }, label),
        inputOf('number', value, { min: 0, max, onchange: (e) => apply(Number(e.target.value)) }));
      fill(details,
        h('div', { class: 'row' }, num('R', c.r, 255, (v) => set(toHex({ ...c, r: v }))), num('G', c.g, 255, (v) => set(toHex({ ...c, g: v }))), num('B', c.b, 255, (v) => set(toHex({ ...c, b: v })))),
        h('div', { class: 'row' }, num('H', hsl.h, 360, (v) => set(toHex({ ...fromHsl({ ...hsl, h: v }), a: c.a }))), num('S', hsl.s, 100, (v) => set(toHex({ ...fromHsl({ ...hsl, s: v }), a: c.a }))),
          num('L', hsl.l, 100, (v) => set(toHex({ ...fromHsl({ ...hsl, l: v }), a: c.a })))),
        h('div', { class: 'row' },
          h('button', { class: 'btn small', onclick: () => { clipboard = t.colors[key]; navigator.clipboard?.writeText(clipboard).catch(() => {}); toast(`Copied ${clipboard}`); } }, icon('content_copy'), 'Copy'),
          h('button', { class: 'btn small', onclick: async () => {
            let text = clipboard;
            try { const sys = (await navigator.clipboard.readText()).trim(); if (HEX.test(sys)) text = sys; } catch { /* only our own copy */ }
            if (text) set(text); else toast('Copy a color first.', true);
          } }, icon('content_paste'), 'Paste')));
    }

    picker.addEventListener('input', () => set(picker.value + (parse(t.colors[key]).a < 1 ? t.colors[key].slice(7) : ''), true));
    picker.addEventListener('change', () => end());
    hex.addEventListener('input', () => { const v = hex.value.trim(); if (HEX.test(v)) set(v); else hex.classList.add('invalid'); });
    hex.addEventListener('blur', () => show());
    alpha.addEventListener('change', () => { const a = Math.max(0, Math.min(100, Number(alpha.value) || 0)) / 100; set(toHex({ ...parse(t.colors[key]), a })); });
    fill(row,
      h('label', { class: 'swatch', title: 'Choose a color' }, swatch, picker),
      h('div', { class: 'grow-col', title: LABEL[key] }, h('div', { class: 'clip' }, LABEL[key]), h('div', { class: 'mono faint' }, key)),
      hex, alpha, h('span', { class: 'mono faint' }, '%'), resetBtn,
      h('button', { class: 'btn ghost icon-only', title: 'RGB, HSL, copy and paste', 'aria-label': `More for ${LABEL[key]}`, 'aria-expanded': String(ui.open === key),
        onclick: () => { ui.open = ui.open === key ? null : key; drawPanel(); } }, icon(ui.open === key ? 'expand_less' : 'expand_more')));
    show();
    return h('div', {}, row, ui.open === key && details);
  }

  async function startFrom(value) {
    const [kind, id] = value.split(':');
    let state;
    if (kind === 'preset') {
      const p = info.presets.find((x) => x.id === id);
      state = { theme: { ...work.theme, mode: p.mode, colors: clone(p.colors), shape: clone(p.shape), typography: clone(p.typography) }, motif: work.motif, copy: work.copy };
    } else {
      const src = await call('theme_details', { theme: id });
      motifs.set(`theme:${id}`, src.motif);
      state = { theme: { ...work.theme, mode: src.theme.mode, colors: clone(src.theme.colors), shape: clone(src.theme.shape), typography: clone(src.theme.typography),
        ...(src.theme.motif ? { motif: clone(src.theme.motif) } : {}) }, motif: src.theme.motif ? `theme:${id}` : null, copy: work.copy };
      if (!src.theme.motif) delete state.theme.motif;
    }
    replaceAll(JSON.stringify(state), 'Colors, shape and fonts loaded. Name and details are kept. Undo brings back the previous look.');
  }

  async function fromStitch() {
    const picked = await pickStitch();
    if (!picked) return;
    const { variant } = picked;
    const theme = { ...work.theme, mode: variant.mode, colors: clone(variant.colors), shape: clone(variant.shape), typography: clone(variant.typography) };
    if (!isCustom()) theme.name = picked.name;
    // The design's own background art replaces the current one; a design without art keeps it.
    const art = stitchArt(variant);
    if (art) theme.motif = art.motif;
    replaceAll(JSON.stringify({ ...work, theme, motif: art ? art.key : work.motif }));
    stitchNotes(variant.notes);
  }

  const PANELS = {
    theme() {
      const t = work.theme;
      const text = (label, key, max, hint) => {
        const input = inputOf('text', t[key] ?? '', { maxlength: max });
        input.addEventListener('input', () => change((th) => { if (input.value) th[key] = input.value; else if (key !== 'name') delete th[key]; }, { live: true }));
        input.addEventListener('change', () => end());
        return field(label, input, hint);
      };
      const source = select([['', 'Choose…'], ...info.presets.map((p) => [`preset:${p.id}`, `Preset: ${p.name}`]),
        ...info.themes.map((x) => [`theme:${x.id}`, `${x.builtIn ? 'Built-in' : 'Custom'}: ${x.name}`])], '', { 'aria-label': 'Start from' });
      return [
        text('Name', 'name', 64, isCustom() ? `Custom theme “${work.theme.id}”, version ${t.version}. Saving changes makes the next version; earlier ones are kept.` : 'Saving makes a new custom theme. Built-in themes are never changed.'),
        h('div', { class: 'grid form-two' }, text('Author', 'author', 64), field('Mode', h('div', { class: 'segmented', role: 'group', 'aria-label': 'Light or dark' },
          [['dark', 'Dark'], ['light', 'Light']].map(([m, n]) => h('button', { type: 'button', 'aria-pressed': String(t.mode === m), onclick: () => { change((th) => { th.mode = m; }); drawPanel(); } }, n))),
        'Tells apps whether the theme is light or dark. Colors stay as they are.')),
        text('Description', 'description', 200),
        h('h3', {}, 'Start from'),
        h('div', { class: 'row' }, source, h('button', { class: 'btn small', onclick: () => { if (source.value) startFrom(source.value); } }, icon('download'), 'Load look'),
          h('button', { class: 'btn small', title: 'Colors, fonts and corners from a design exported from Google Stitch (code.html or ZIP). Only the file is read.',
            onclick: fromStitch }, icon('design_services'), 'From Stitch')),
        h('div', { class: 'row' }, info.presets.map((p) => h('button', { class: 'preset', type: 'button', title: `Load the ${p.name} preset`, onclick: () => startFrom(`preset:${p.id}`) },
          h('span', { class: 'preset-dots' }, ['background', 'surface', 'primary', 'secondary', 'accent'].map((k) => h('span', { style: { background: p.colors[k] } }))), p.name))),
        h('h3', {}, 'Palettes'),
        palettes.length ? h('div', { class: 'stack', style: { gap: '6px' } }, palettes.map((p) => h('div', { class: 'spread' },
          h('span', { class: 'row' }, h('span', { class: 'preset-dots' }, Object.values(p.colors).slice(0, 8).map((c) => h('span', { style: { background: c } }))), p.name),
          h('span', { class: 'row' },
            h('button', { class: 'btn small', onclick: () => { change((th) => Object.assign(th.colors, p.colors)); drawPanel(); toast(`Palette “${p.name}” applied.`); } }, 'Apply'),
            h('button', { class: 'btn ghost icon-only', 'aria-label': `Delete palette ${p.name}`, title: 'Delete palette', onclick: async () => {
              if (await confirmDialog({ title: `Delete palette “${p.name}”?`, confirm: 'Delete', danger: true })) { const next = await attempt(() => call('palette_delete', { palette: p.id })); if (next) { palettes = next; drawPanel(); } }
            } }, icon('delete'))))))
          : h('p', { class: 'soft' }, 'Save this theme’s colors as a palette to use them in other themes.'),
        h('button', { class: 'btn small', style: { alignSelf: 'flex-start' }, onclick: async () => {
          const name = inputOf('text', `${t.name} colors`, { maxlength: 60, required: true });
          const next = await formDialog({ title: 'Save colors as palette', confirm: 'Save', body: [field('Name', name)],
            submit: () => call('palette_save', { palette: { name: name.value, colors: t.colors } }) });
          if (next) { palettes = next; drawPanel(); toast('Palette saved.'); }
        } }, icon('palette'), 'Save colors as palette'),
        h('h3', {}, 'Recover'),
        h('div', { class: 'row' },
          h('button', { class: 'btn small', disabled: snap() === origin ? true : null, onclick: () => replaceAll(origin, 'Back to where you started. Undo brings your changes back.') }, icon('restart_alt'), 'Reset to start'),
          saved && h('button', { class: 'btn small', disabled: snap() === saved ? true : null, onclick: () => replaceAll(saved, 'Last saved version restored.') }, icon('history'), 'Restore last saved')),
        history.length > 0 && h('div', { class: 'stack', style: { gap: '6px' } }, h('p', { class: 'mono faint' }, 'Earlier saved versions. Loading one only changes the editor; save to keep it.'),
          history.slice(0, 8).map((v) => h('div', { class: 'spread' }, h('span', { class: 'mono soft' }, `${(v.savedAt ?? '').replace('T', ' ').slice(0, 16)} · v${v.themeVersion} · ${v.name}`),
            h('button', { class: 'btn small', onclick: async () => {
              const old = await attempt(() => call('theme_version', { theme: work.theme.id, version: v.version }));
              if (!old) return;
              motifs.set(`saved:${v.version}`, old.motif);
              const theme = clone(old.theme); delete theme.builtIn;
              theme.version = work.theme.version;
              replaceAll(JSON.stringify({ theme, motif: old.motif ? `saved:${v.version}` : null, copy: false }), 'Earlier version loaded into the editor.');
            } }, 'Load'))))];
    },
    colors() {
      return [h('p', { class: 'mono faint' }, 'Buttons, inputs, hover and selection states are made from these colors in every app. Opacity below 100% lets the background art shine through where an app supports it.'),
        GROUPS.map(([name, keys]) => h('div', { class: 'stack', style: { gap: '4px' } }, h('h3', {}, name), keys.map(colorRow)))];
    },
    shape() {
      const t = work.theme;
      const fontSelect = (role) => select(info.fonts.filter((f) => f.roles.includes(role)).map((f) => [f.id, f.family]), t.typography[role], {
        'aria-label': `${role} font`, onchange: (e) => change((th) => { th.typography[role] = e.target.value; }) });
      const round = inputOf('range', t.shape.roundness, { min: 0, max: 20, 'aria-label': 'Roundness' });
      const roundValue = h('span', { class: 'mono soft' }, `${t.shape.roundness}`);
      round.addEventListener('input', () => { change((th) => { th.shape.roundness = Number(round.value); }, { live: true }); roundValue.textContent = round.value; });
      round.addEventListener('change', () => end());
      return [
        field('Corner roundness', h('div', { class: 'row' }, h('div', { class: 'grow' }, round), roundValue), '0 is square corners, 20 very round.'),
        field('Border thickness', h('div', { class: 'segmented', role: 'group', 'aria-label': 'Border thickness' }, [1, 2].map((w) =>
          h('button', { type: 'button', 'aria-pressed': String(t.shape.borderWidth === w), onclick: () => { change((th) => { th.shape.borderWidth = w; }); drawPanel(); } }, `${w} px`)))),
        field('Heading font', fontSelect('heading')),
        field('Body font', fontSelect('body')),
        h('p', { class: 'muted-box mono faint' }, 'Numbers and code always use Space Mono. Font sizes, weights, spacing, density and shadows are not part of the shared theme format, so each app keeps its own; they are not offered here rather than pretending they would work.')];
    },
    art() {
      const t = work.theme;
      const withArt = info.themes.filter((x) => x.motif);
      const current = work.motif?.startsWith('theme:') ? work.motif.slice(6) : work.motif ? '__saved' : '';
      const choice = select([['', 'No background art'], ...(work.motif && !work.motif.startsWith('theme:') ? [['__saved', work.motif.startsWith('stitch:') ? 'From the Stitch design' : 'From the loaded version']] : []),
        ...withArt.map((x) => [x.id, `${x.motif} (${x.name})`])], current, {
        'aria-label': 'Background art', onchange: async (e) => {
          const id = e.target.value;
          if (id === '__saved') return;
          if (id) await motifText(`theme:${id}`);
          change((th) => {
            if (!id) delete th.motif;
            else th.motif = { file: 'motif.svg', label: withArt.find((x) => x.id === id).motif.slice(0, 120), opacity: th.motif?.opacity ?? 0.6 };
          });
          work.motif = id ? `theme:${id}` : null;
          drawPreview(); drawPanel();
        } });
      const parts = [field('Background art', choice, 'Art comes from the themes you have. Only checked, allowed drawing elements are used.')];
      if (t.motif) {
        const op = inputOf('range', Math.round((t.motif.opacity ?? 1) * 100), { min: 0, max: 100, 'aria-label': 'Art opacity' });
        const opValue = h('span', { class: 'mono soft' }, `${op.value}%`);
        op.addEventListener('input', () => { change((th) => { th.motif.opacity = Number(op.value) / 100; }, { live: true }); opValue.textContent = `${op.value}%`; });
        op.addEventListener('change', () => end());
        const label = inputOf('text', t.motif.label ?? '', { maxlength: 120 });
        label.addEventListener('input', () => change((th) => { th.motif.label = label.value; }, { live: true }));
        label.addEventListener('change', () => end());
        parts.push(field('Visibility', h('div', { class: 'row' }, h('div', { class: 'grow' }, op), opValue)), field('Name of the art', label));
      }
      const showing = info.apps.filter((a) => a.capabilities.includes('motif')).map((a) => a.name);
      const list = showing.length > 1 ? `${showing.slice(0, -1).join(', ')} and ${showing.at(-1)}` : showing.join('');
      parts.push(h('p', { class: 'mono faint' }, `Shown by ${list || 'no app yet'}. Other apps show only colors and fonts.`));
      return parts;
    },
    checks() {
      const t = work.theme;
      const rows = report.contrast.map((c) => {
        const [fgKey, bgKey] = c.pair.split(' / ');
        const tip = c.ok ? null : suggestion(t.colors[fgKey], bgKey === 'background' ? t.colors.background : t.colors[bgKey], c.minimum, t.colors.background, t.mode);
        return h('div', { class: `check-row${c.ok ? '' : ' fail'}` },
          icon(c.ok ? 'check_circle' : 'warning', true),
          h('div', { class: 'grow-col' }, h('div', {}, c.label), h('div', { class: 'mono faint' }, `${fgKey} on ${bgKey}`)),
          h('span', { class: 'sample', style: { color: t.colors[fgKey], background: t.colors[bgKey] } }, 'Aa'),
          h('span', { class: `mono ${c.ok ? 'good' : 'bad'}` }, `${c.ratio.toFixed(1)} : 1`), h('span', { class: 'mono faint' }, `min ${c.minimum}`),
          tip && h('button', { class: 'btn small', title: `Change ${LABEL[fgKey]} to ${tip.hex} (${tip.ratio.toFixed(1)} : 1)`,
            onclick: () => { change((th) => { th.colors[fgKey] = tip.hex; }); drawPanel(); toast(`${LABEL[fgKey]} is now ${tip.hex}. Undo brings the old color back.`); } },
          h('span', { class: 'mini-swatch', style: { background: tip.hex } }), `Use ${tip.hex}`));
      });
      const failing = report.contrast.filter((c) => !c.ok).length;
      return [
        report.problem ? h('p', { class: 'muted-box bad' }, icon('error'), ` This theme cannot be saved yet: ${report.problem}`) : null,
        h('p', { class: failing ? 'soft' : 'good' }, failing ? `${failing} combination${failing === 1 ? ' is' : 's are'} hard to read. Suggestions change only the text or accent color, and only when you choose them.` : 'All important combinations are easy to read.'),
        h('div', { class: 'stack', style: { gap: '6px' } }, rows),
        h('p', { class: 'mono faint' }, 'Contrast as in WCAG 2. Text needs 4.5 : 1 (main text 7 : 1), icons, focus rings and selections 3 : 1. Transparent surfaces are measured over the main background.')];
    },
    advanced() {
      const json = JSON.stringify(work.theme, null, 2);
      const area = textArea(json, { rows: 22, class: 'mono code', spellcheck: 'false', 'aria-label': 'Theme as JSON' });
      const note = h('p', { class: 'mono faint' }, 'Edit the theme directly. Background art is chosen under “Background”; its drawing is not part of this text.');
      return [note, area, h('div', { class: 'row' },
        h('button', { class: 'btn small primary', onclick: async () => {
          let data;
          try { data = JSON.parse(area.value); } catch (e) { toast(`Not valid JSON: ${e.message}`, true); return; }
          const result = await attempt(() => call('theme_check', { theme: { ...data, id: data.id ?? work.theme.id } }));
          if (!result) return;
          if (result.problem) { toast(`Not applied: ${result.problem}`, true); return; }
          if (data.motif && !work.motif) { toast('Choose the background art under “Background” first.', true); return; }
          replaceAll(JSON.stringify({ ...work, theme: { ...data, id: work.theme.id, version: work.theme.version } }), 'Applied.');
        } }, icon('check'), 'Apply text'),
        h('button', { class: 'btn small', onclick: () => { navigator.clipboard?.writeText(json).then(() => toast('Copied.'), () => toast('Copying is not possible here.', true)); } }, icon('content_copy'), 'Copy'),
        h('button', { class: 'btn small', onclick: () => drawPanel() }, icon('undo'), 'Discard text changes'))];
    },
  };

  function drawPanel() { fill(panel, PANELS[ui.tab]()); }

  // ---- preview -----------------------------------------------------------------------------------
  const appOf = () => info.apps.find((a) => a.id === ui.app);

  function mockHome() {
    const nav = h('div', { class: 'pv-nav' }, h('div', { class: 'pv-brand' }, icon('home'), h('strong', {}, 'TempestHome')),
      [['dashboard', 'Dashboard', true], ['task_alt', 'Tasks'], ['calendar_month', 'Calendar'], ['palette', 'Themes']].map(([sym, label, on]) =>
        h('div', { class: `pv-link${on ? ' on' : ''}` }, icon(sym), label)));
    const body = {
      home: () => [h('div', { class: 'card hero' }, h('div', {}, h('h2', {}, 'Good evening.'), h('p', { class: 'soft' }, 'Monday, 21 December')), h('div', { class: 'clock' }, '19:42')),
        h('div', { class: 'grid two' },
          h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('today'), 'Today')),
            h('div', { class: 'stack' }, h('div', { class: 'mini-task' }, icon('radio_button_unchecked'), h('span', { class: 'grow' }, 'Finish the theme'), h('span', { class: 'chip bad' }, 'URGENT')),
              h('div', { class: 'mini-task' }, icon('radio_button_unchecked'), h('span', { class: 'grow' }, 'Water the plants'), h('span', { class: 'mono soft' }, '18:00')))),
          h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('auto_stories'), 'Reading')), h('p', {}, '1 / 12 books'), progressBar(42, 'Example progress'),
            h('p', { class: 'mono faint', style: { marginTop: '8px' } }, 'Muted text for details'))),
        h('div', { class: 'row' }, h('button', { class: 'btn primary', type: 'button' }, icon('add'), 'Primary'), h('button', { class: 'btn secondary', type: 'button' }, 'Secondary'),
          h('button', { class: 'btn', type: 'button' }, 'Normal'), h('button', { class: 'btn danger', type: 'button' }, 'Delete'), h('span', { class: 'chip fill' }, 'CHIP'), h('a', { href: '#', onclick: (e) => e.preventDefault() }, 'A link'))],
      forms: () => [h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, 'Form')),
        h('div', { class: 'grid form-two' }, field('Name', inputOf('text', 'Tempest')), field('Category', select([['a', 'Learning'], ['b', 'Games']], 'a'))),
        field('Notes', textArea('Text in an input field', { rows: 2 })),
        h('div', { class: 'row', style: { marginTop: '10px' } }, h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: true }), 'A checkbox'), switchButton(true, 'A switch', () => {}), h('span', { class: 'focus-demo' }, 'Focused field'))),
      h('div', { class: 'dialog pv-dialog' }, h('h2', {}, 'Delete “Old theme”?'), h('p', { class: 'soft' }, 'Dialogs look like this.'),
        h('div', { class: 'actions' }, h('button', { class: 'btn', type: 'button' }, 'Cancel'), h('button', { class: 'btn danger', type: 'button' }, 'Delete')))],
      lists: () => [h('div', { class: 'card' }, h('table', { class: 'list' }, h('thead', {}, h('tr', {}, ['Date', 'Note', 'Source', 'Amount'].map((x) => h('th', {}, x)))),
        h('tbody', {}, [['Sun 20 Dec', 'Supermarket', 'Manual', '−€62.40', ''], ['Thu 17 Dec', 'Salary', 'Repeating', '+€2,850.00', 'good'], ['Tue 15 Dec', 'Game DLC', 'Imported', '−€59.99', '']].map(([d, n, s, a, c], i) =>
          h('tr', { class: i === 1 ? 'pv-selected' : '' }, h('td', { class: 'mono' }, d), h('td', {}, n), h('td', {}, h('span', { class: 'chip soft' }, s)), h('td', { class: `mono ${c}` }, a)))))),
      h('div', { class: 'card' }, h('div', { class: 'stack' }, ['Selected row', 'Hovered row', 'Normal row'].map((x, i) =>
        h('div', { class: `pv-item${i === 0 ? ' on' : i === 1 ? ' hover' : ''}` }, icon(i ? 'description' : 'check_circle'), x))))],
      notify: () => [h('div', { class: 'stack' },
        h('div', { class: 'toast' }, icon('check_circle'), h('span', {}, 'Saved. Everything went well.')),
        h('div', { class: 'toast error' }, icon('error'), h('span', {}, 'Something could not be done.')),
        h('div', { class: 'card pv-notice' }, h('div', { class: 'row' }, icon('notifications_active'), h('strong', {}, 'Water the plants')), h('p', { class: 'soft' }, 'Reminder · 08:00'),
          h('div', { class: 'row' }, h('button', { class: 'btn small', type: 'button' }, 'Snooze'), h('button', { class: 'btn small primary', type: 'button' }, 'Done'))),
        h('p', { class: 'mono faint' }, 'Windows draws its own notifications; TempestHome shows these messages in its window.'))],
    }[ui.template]();
    return h('div', { class: 'pv-app' }, nav, h('div', { class: 'pv-main stack' }, body));
  }

  function mockApp(app) {
    const bar = (sym, title, ...rest) => h('div', { class: 'pv-top' }, icon(sym), h('strong', { class: 't-heading' }, title), h('span', { class: 'grow' }), ...rest);
    const list = (rows) => h('div', { class: 'card stack', style: { gap: '2px', padding: '8px' } }, rows.map(([sym, a, b, on]) =>
      h('div', { class: `pv-item${on ? ' on' : ''}` }, icon(sym), h('span', { class: 'grow' }, a), h('span', { class: 'mono soft' }, b))));
    const views = {
      tempestplayer: () => [bar('play_circle', 'TempestPlayer', h('span', { class: 'chip fill' }, 'LIBRARY')),
        list([['music_note', 'Resonance', '3:32', true], ['music_note', 'Odyssey', '4:05'], ['music_note', 'New Machines', '3:48']]),
        h('div', { class: 'card pv-player' }, icon('skip_previous'), h('button', { class: 'btn primary icon-only', type: 'button' }, icon('pause')), icon('skip_next'),
          h('div', { class: 'grow' }, progressBar(40, 'Playback')), h('span', { class: 'mono soft' }, '1:24 / 3:32'))],
      tempestdl: () => [bar('download', 'TempestDL'), h('div', { class: 'row' }, h('div', { class: 'grow' }, inputOf('text', 'https://…')), h('button', { class: 'btn primary', type: 'button' }, 'Download')),
        h('div', { class: 'card stack' }, [['Album – 12 tracks', 72], ['Playlist – 40 videos', 18]].map(([n, p]) => h('div', { class: 'stack', style: { gap: '4px' } },
          h('div', { class: 'spread' }, h('span', {}, n), h('span', { class: 'mono soft' }, `${p}%`)), progressBar(p, n))))],
      tempestedit: () => [bar('handyman', 'TempestEdit', h('button', { class: 'btn small', type: 'button' }, 'Open file')),
        h('div', { class: 'grid two' }, list([['image', 'photo.png', '2.1 MB', true], ['movie', 'clip.mp4', '48 MB']]),
          h('div', { class: 'card stack' }, field('Format', select([['webp', 'WebP']], 'webp')), field('Quality', inputOf('range', 80)), h('button', { class: 'btn primary', type: 'button' }, 'Convert')))],
      tempestwatch: () => [bar('live_tv', 'TempestTrack', h('span', { class: 'chip fill' }, 'WATCHING')),
        h('div', { class: 'pv-posters' }, ['Show A', 'Film B', 'Anime C', 'Show D'].map((n, i) => h('div', { class: 'pv-poster' }, h('div', { class: 'pv-poster-art' }, icon('movie')),
          h('div', { class: 'clip' }, n), progressBar([80, 30, 55, 10][i], n))))],
    };
    return h('div', { class: 'pv-app single' }, h('div', { class: 'pv-main stack' }, views[app.id]()));
  }

  function drawPreview() {
    const app = appOf();
    const caps = new Set(app.capabilities);
    const theme = clone(work.theme);
    if (!caps.has('shape')) theme.shape = { roundness: 8, borderWidth: 1 };
    const art = caps.has('motif') && work.motif ? motifs.get(work.motif) : null;
    window.TempestTheme.apply(theme, { root: frame, motifSvg: art, motifHost: motifLayer });
    if (!caps.has('typography')) { frame.style.removeProperty('--t-font-heading'); frame.style.removeProperty('--t-font-body'); frame.style.removeProperty('--t-font-heading-weight'); }
    if (!caps.has('transparency')) {
      for (const key of ['surface', 'surfaceLow', 'surfaceHigh', 'surfaceHighest', 'border']) {
        const c = parse(theme.colors[key]);
        if (c.a < 1) {
          const solid = over(c, parse(theme.colors.background.slice(0, 7)));
          const kebab = key.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`);
          frame.style.setProperty(`--t-${kebab}`, toHex(solid));
          frame.style.setProperty(`--t-${kebab}-rgb`, `${Math.round(solid.r)} ${Math.round(solid.g)} ${Math.round(solid.b)}`);
        }
      }
    }
    if (!caps.size) {
      fill(stage, h('div', { class: 'pv-none' }, icon('block'), h('h2', {}, `${app.name} does not use Tempest themes yet`), h('p', { class: 'soft' }, 'There is nothing to preview. It keeps its own look until it supports the shared theme format.')));
    } else {
      fill(stage, app.id === 'tempesthome' ? mockHome() : mockApp(app));
    }
    const missing = Object.keys(CAPS).filter((k) => !caps.has(k)).map((k) => CAPS[k]);
    previewNote.textContent = !caps.size ? '' : app.id === 'tempesthome'
      ? 'TempestHome uses everything in the theme.'
      : `Approximate preview. ${app.name} uses ${[...caps].filter((k) => CAPS[k]).map((k) => CAPS[k]).join(', ')}${missing.length ? `; not ${missing.join(', ')}` : ''}.`;
  }

  function drawPreviewBar() {
    fill(previewBar,
      select(info.apps.map((a) => [a.id, a.capabilities.length ? a.name : `${a.name} (no theme support)`]), ui.app, { 'aria-label': 'Preview for app', onchange: (e) => { ui.app = e.target.value; drawPreviewBar(); drawPreview(); } }),
      ui.app === 'tempesthome' && h('div', { class: 'segmented', role: 'group', 'aria-label': 'Preview example' }, TEMPLATES.map(([k, n]) =>
        h('button', { type: 'button', 'aria-pressed': String(ui.template === k), onclick: () => { ui.template = k; drawPreviewBar(); drawPreview(); } }, n))));
  }

  function drawAll() { drawTabs(); drawPanel(); drawPreviewBar(); refresh(); drawTools(); }

  const keys = (e) => {
    if (!(e.ctrlKey || e.metaKey) || document.querySelector('.scrim')) return;
    const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName) && document.activeElement.type !== 'range' && document.activeElement.type !== 'color';
    if (typing) return;
    if (e.key.toLowerCase() === 'z' && !e.shiftKey) { e.preventDefault(); undo(); }
    if (e.key.toLowerCase() === 'y' || (e.key.toLowerCase() === 'z' && e.shiftKey)) { e.preventDefault(); redo(); }
  };
  document.addEventListener('keydown', keys);
  drawAll();
  if (draft) toast('Your unsaved changes are back.');
  else if (start.stitch) stitchNotes(start.stitch.variant.notes);

  return () => {
    document.removeEventListener('keydown', keys);
    clearTimeout(checkTimer);
    // unsaved work is kept for this session, so leaving the page never loses it
    const changed = saved ? saved !== snap() : origin !== snap() || work.theme.id === 'stitch';  // an imported design is unsaved work
    view.app.creatorDraft = changed ? { work, origin, saved, past, future, history, motifs: [...motifs] } : null;
  };
}
