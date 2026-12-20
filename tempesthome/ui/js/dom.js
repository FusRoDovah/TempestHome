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

export function icon(name, filled = false) {
  return h('span', { class: filled ? 'icon filled' : 'icon', 'aria-hidden': 'true' }, name);
}

export function toast(text, error = false) {
  const box = h('div', { class: error ? 'toast error' : 'toast', role: error ? 'alert' : 'status' },
    icon(error ? 'error' : 'check_circle'), h('div', {}, text));
  document.getElementById('toasts').append(box);
  setTimeout(() => box.remove(), error ? 7000 : 3500);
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
        h('div', { class: 'actions' }, h('button', { class: 'btn', onclick: () => close(false) }, cancel), yes)));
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
