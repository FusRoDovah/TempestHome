// Small helpers to build the page. Text is always set as text, never as HTML.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith('on') && typeof value === 'function') el.addEventListener(key.slice(2), value);
    else if (key === 'style' && typeof value === 'object') Object.assign(el.style, value);
    else el.setAttribute(key, value === true ? '' : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

/** Replaces an element's children like h() adds them: null, undefined and false are left out. */
export function fill(el, ...children) {
  el.replaceChildren(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false)
    .map((c) => (c instanceof Node ? c : document.createTextNode(String(c)))));
  return el;
}

export function icon(name, filled = false) {
  return h('span', { class: filled ? 'icon filled' : 'icon', 'aria-hidden': 'true' }, name);
}

export function toast(text, error = false, link = null) {
  const box = h('div', { class: error ? 'toast error' : 'toast', role: error ? 'alert' : 'status' },
    icon(error ? 'error' : link ? 'notifications_active' : 'check_circle'), h('div', {}, text),
    link && h('a', { class: 'btn small', href: link, onclick: () => box.remove() }, 'Open'));
  document.getElementById('toasts').append(box);
  setTimeout(() => box.remove(), error || link ? 9000 : 3500);
}

/** Runs work and shows its error as a toast. Returns undefined on failure. */
export async function attempt(work) {
  try {
    return await work();
  } catch (problem) {
    toast(problem.message || String(problem), true);
    return undefined;
  }
}

/** A dialog that asks before something is done. Resolves true or false. */
export function confirmDialog({ title, body = [], confirm = 'OK', danger = false, cancel = 'Cancel' }) {
  return new Promise((resolve) => {
    const previous = document.activeElement;
    const close = (answer) => { scrim.remove(); document.removeEventListener('keydown', keys); previous?.focus?.(); resolve(answer); };
    const yes = h('button', { class: danger ? 'btn danger' : 'btn primary', onclick: () => close(true) }, confirm);
    const scrim = h('div', { class: 'scrim', onclick: (e) => { if (e.target === scrim) close(false); } },
      h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
        h('h2', {}, title), ...[body].flat(),
        h('div', { class: 'actions' }, cancel !== null && h('button', { class: 'btn', onclick: () => close(false) }, cancel), yes)));
    const keys = (e) => { if (e.key === 'Escape') close(false); };
    document.addEventListener('keydown', keys);
    document.body.append(scrim);
    yes.focus();
  });
}

export function switchButton(checked, label, onchange, disabled = false) {
  return h('button', { type: 'button', class: 'switch', role: 'switch', 'aria-checked': String(!!checked), disabled,
    onclick: () => onchange(!checked) }, h('span', { class: 'track' }), label && h('span', {}, label));
}

export function segmented(options, value, onchange, label) {
  return h('div', { class: 'segmented', role: 'group', 'aria-label': label },
    options.map(([key, text]) => h('button', { type: 'button', 'aria-pressed': String(key === value), onclick: () => onchange(key) }, text)));
}

export function bytes(n) {
  if (!n) return '0 MB';
  return n >= 1e9 ? `${(n / 1e9).toFixed(2)} GB` : `${(n / 1e6).toFixed(1)} MB`;
}

/**
 * A dialog with a form. `submit` runs on the main button; the dialog only closes when it returns
 * something other than undefined (so a refused value keeps what the user typed). Other buttons:
 * `extra: [{ label, danger, run }]`, each closing with what `run` returns (undefined keeps it open).
 * Resolves with the result, or null when cancelled.
 */
export function formDialog({ title, body = [], confirm = 'Save', submit, extra = [], wide = false }) {
  return new Promise((resolve) => {
    const previous = document.activeElement;
    let busy = false;
    const close = (answer) => { scrim.remove(); document.removeEventListener('keydown', keys); previous?.focus?.(); resolve(answer); };
    const run = async (work) => {
      if (busy) return;
      busy = true;
      try {
        const result = await attempt(work);
        if (result !== undefined) close(result);
      } finally { busy = false; }
    };
    const form = h('form', { class: 'stack', onsubmit: (e) => { e.preventDefault(); run(submit); } }, ...[body].flat());
    // Extra actions (cover, delete...) form their own wrapping group, so a dialog with many of them
    // moves Cancel and the confirm button to a line of their own instead of running past its edge.
    const buttons = h('div', { class: 'actions' },
      extra.length > 0 && h('div', { class: 'extra' },
        extra.map((b) => h('button', { type: 'button', class: b.danger ? 'btn ghost danger-text' : 'btn ghost', onclick: () => run(b.run) }, b.icon && icon(b.icon), b.label))),
      h('div', { class: 'main' },
        h('button', { type: 'button', class: 'btn', onclick: () => close(null) }, 'Cancel'),
        h('button', { type: 'button', class: 'btn primary', onclick: () => run(submit) }, confirm)));
    const scrim = h('div', { class: 'scrim', onclick: (e) => { if (e.target === scrim) close(null); } },
      h('div', { class: wide ? 'dialog wide' : 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
        h('h2', {}, title), form, buttons));
    const keys = (e) => { if (e.key === 'Escape') close(null); };
    document.addEventListener('keydown', keys);
    document.body.append(scrim);
    (form.querySelector('input, textarea, select') || buttons.querySelector('.btn.primary')).focus();
  });
}

/** A labelled form field around an input. */
export function field(label, control, hint) {
  return h('label', { class: 'field' }, h('span', {}, label), control, hint && h('span', { class: 'mono faint' }, hint));
}

export function select(options, value, attrs = {}) {
  return h('select', attrs, options.map(([key, text]) => h('option', { value: key, selected: String(key) === String(value ?? '') ? true : null }, text)));
}

export function inputOf(type, value, attrs = {}) {
  const el = h('input', { type, ...attrs });
  el.value = value ?? '';
  return el;
}

export function textArea(value, attrs = {}) {
  const el = h('textarea', { rows: 3, ...attrs });
  el.value = value ?? '';
  return el;
}

/** A list from which suggestions for an input come (categories, tags). */
export function suggestions(id, values) {
  return h('datalist', { id }, values.map((v) => h('option', { value: v })));
}
