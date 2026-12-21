// Music & Media (spec section 10): shortcuts to music, videos and folders, and what TempestPlayer,
// TempestDL and TempestWatch share. TempestHome plays nothing itself; files open in TempestPlayer.

import { call } from '../api.js';
import { h, icon } from '../dom.js';
import { sharedActivity, shortcutList } from '../library.js';

export async function media(view) {
  const { boot } = view.app;
  const shared = await call('activity', { apps: ['tempestplayer', 'tempestdl', 'tempestwatch'] });
  if (!view.current()) return null;
  const player = shared.tempestplayer;
  view.header('Music & Media', player.installed ? 'Files open in TempestPlayer' : 'Files open in your default player until TempestPlayer is installed',
    player.installed && h('button', { class: 'btn primary', onclick: () => call('app_launch', { app: 'tempestplayer' }) }, icon('play_circle'), 'Open TempestPlayer'));
  view.add(
    h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('library_music'), 'Favorites & library shortcuts')),
      shortcutList('media', [['file', 'Music or video'], ['folder', 'Folder'], ['link', 'Web address']], {
        empty: 'Add favorite songs, albums, playlists, videos or your music folders for quick access.', searchable: true,
        openHint: player.installed ? 'Music and video files open in TempestPlayer. Folders open in Explorer.' : null })),
    h('div', { class: 'grid two' },
      sharedActivity(player, boot.settings, { title: 'Recently played', symbol: 'history' }),
      sharedActivity(shared.tempestwatch, boot.settings, { title: 'Currently watching', symbol: 'live_tv' })),
    sharedActivity(shared.tempestdl, boot.settings, { title: 'Recent downloads', symbol: 'download' }));
  return null;
}
