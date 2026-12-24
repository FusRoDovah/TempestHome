// Changing where Tempest apps are installed (services/programs_folder.py). The chosen folder is checked and
// what would be moved is shown before anything changes. Used by Settings and the first-run setup.

import { call } from './api.js';
import { attempt, confirmDialog, h, toast } from './dom.js';

const names = (list) => (list.length > 1 ? `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}` : list[0]);

/** Lets the user pick a folder (or the default one) and moves the installed apps there.
 *  Returns the new boot.folders, or null when nothing changed. */
export async function changeProgramsFolder(useDefault = false) {
  const plan = await attempt(() => call('programs_folder_choose', { default: useDefault }));
  if (!plan) return null;
  const { moves } = plan;
  const ok = await confirmDialog({
    title: useDefault ? 'Use the default folder?' : 'Install Tempest apps here?',
    body: [
      h('p', { class: 'mono', style: { wordBreak: 'break-all' } }, plan.path),
      moves.length
        ? h('p', { class: 'soft' }, `${names(moves)} ${moves.length === 1 ? 'is' : 'are'} moved there now. Close ${moves.length === 1 ? 'it' : 'them'} first. `,
          'Settings and libraries of the apps are kept elsewhere and are not touched.')
        : h('p', { class: 'soft' }, 'Nothing is installed yet. Tempest apps you install from now on go there.'),
      h('p', { class: 'mono faint' }, 'Each app gets its own folder inside it.'),
    ],
    confirm: moves.length ? 'Move apps' : 'Use this folder',
  });
  if (!ok) return null;
  const done = await attempt(() => call('programs_folder_move'));
  if (!done) return null;
  toast(done.moved.length ? `${names(done.moved)} moved to ${done.folders.programs}.` : `Tempest apps are installed in ${done.folders.programs} from now on.`);
  return done.folders;
}

/** Moves TempestHome itself (system/relocate.py): to the Tempest apps folder, or to a folder the user picks.
 *  On success the window closes and the moved copy opens. */
export async function moveHome(withApps = false) {
  const plan = await attempt(() => call('home_move_choose', { apps: withApps }));
  if (!plan) return;
  const ok = await confirmDialog({
    title: 'Move TempestHome?',
    body: [
      h('p', { class: 'mono', style: { wordBreak: 'break-all' } }, plan.path),
      h('p', { class: 'soft' }, 'TempestHome is copied there and starts again from its new folder. The old copy is removed afterwards. ',
        'Start with Windows and your shortcuts to TempestHome on the desktop, in the Start menu and on the taskbar follow.'),
      h('p', { class: 'mono faint' }, 'Your data, themes and installed apps are not touched.'),
    ],
    confirm: 'Move and restart',
  });
  if (!ok) return;
  const done = await attempt(() => call('home_move'));
  if (done) toast('TempestHome is starting from its new folder…');
}
