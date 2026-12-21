// Module management (spec section 16): switch on and off, order, reset. Data is never deleted.

import { call } from '../api.js';
import { attempt, confirmDialog, fill, h, icon, switchButton, toast } from '../dom.js';

export async function modules(view) {
  let list = await call('modules');
  if (!view.current()) return null;
  const box = h('div', { class: 'stack' });

  view.header('Manage Modules', 'Switch parts of TempestHome on and off. Switching off only hides a module; its data stays.',
    h('button', { class: 'btn', onclick: async () => {
      if (!await confirmDialog({ title: 'Restore default modules?', body: h('p', { class: 'soft' }, 'The suggested modules are switched on in their original order. No data is deleted.'), confirm: 'Restore' })) return;
      const r = await attempt(() => call('modules_reset'));
      if (r) { list = r; await view.refresh(); draw(); toast('Default modules restored.'); }
    } }, icon('restart_alt'), 'Restore defaults'));

  async function change(work) {
    const r = await attempt(work);
    if (r) { list = r; await view.refresh(); draw(); }
  }

  function card(m, i) {
    const planned = !m.available && !m.core;
    return h('div', { class: `module-card${m.enabled ? ' on' : ''}${planned ? ' planned' : ''}` },
      h('div', { class: 'top' }, icon(m.icon),
        h('div', { class: 'row' },
          h('button', { class: 'btn ghost icon-only', title: 'Move up', 'aria-label': `Move ${m.name} up`, disabled: i === 0,
            onclick: () => change(() => call('module_move', { module: m.id, step: -1 })) }, icon('arrow_upward')),
          h('button', { class: 'btn ghost icon-only', title: 'Move down', 'aria-label': `Move ${m.name} down`, disabled: i === list.length - 1,
            onclick: () => change(() => call('module_move', { module: m.id, step: 1 })) }, icon('arrow_downward')))),
      h('h3', {}, m.name),
      h('p', { class: 'soft' }, m.description),
      h('div', { class: 'spread' },
        m.core ? h('span', { class: 'chip fill' }, 'ALWAYS ON')
          : planned ? h('span', { class: 'chip faint' }, 'PLANNED')
            : switchButton(m.enabled, m.enabled ? 'On' : 'Off', (on) => change(() => call('module_enable', { module: m.id, on }))),
        h('span', { class: 'mono faint' }, `v${m.version}`)),
      m.permissions.length > 0 && h('p', { class: 'mono faint' }, `Uses: ${m.permissions.join(', ')}`));
  }

  function draw() {
    const built = list.filter((m) => m.available || m.core).length;
    fill(box,
      h('div', { class: 'grid three' }, list.map(card)),
      built < list.length && h('p', { class: 'mono faint' }, `${built} of ${list.length} modules are built in this version. Planned modules come with later updates and cannot be switched on yet.`),
      h('p', { class: 'mono faint' }, 'Switching a module off hides it everywhere. Its data stays and is back when you switch it on again.'));
  }
  draw();
  view.add(box);
  return null;
}
