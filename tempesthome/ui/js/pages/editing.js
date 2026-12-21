// Editing (spec section 14): quick access to TempestEdit, favorite files and folders, recent work.
// TempestHome edits nothing itself; TempestEdit does the work.

import { call } from '../api.js';
import { attempt, h, icon, toast } from '../dom.js';
import { sharedActivity, shortcutList } from '../library.js';

export async function editing(view) {
  const { boot } = view.app;
  const [shared, apps] = await Promise.all([call('activity', { apps: ['tempestedit'] }), call('apps')]);
  if (!view.current()) return null;
  const edit = apps.find((a) => a.id === 'tempestedit');
  view.header('Editing', edit.installed ? 'Files open in TempestEdit' : 'TempestEdit is not installed',
    edit.installed
      ? h('button', { class: 'btn primary', onclick: () => attempt(async () => { await call('app_launch', { app: 'tempestedit' }); toast('TempestEdit is starting.'); }) }, icon('handyman'), 'Open TempestEdit')
      : boot.modules.some((m) => m.id === 'applications' && m.enabled) && h('a', { class: 'btn primary', href: '#/apps' }, icon('download'), 'Install TempestEdit'));
  view.add(
    !edit.installed && h('p', { class: 'muted-box soft' }, 'TempestEdit edits, converts and compresses files. Without it, favorite files open in their usual program.'),
    h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('star'), 'Favorite files & folders')),
      shortcutList('editing', [['file', 'File'], ['folder', 'Folder']], {
        empty: 'Add files you edit often, or folders with pictures, videos or documents to work on.', searchable: true,
        openHint: edit.installed ? 'Files open in TempestEdit. Folders open in Explorer.' : null })),
    sharedActivity(shared.tempestedit, boot.settings, { title: 'Recent work in TempestEdit', symbol: 'history' }));
  return null;
}
