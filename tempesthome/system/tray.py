"""The TempestHome icon in the taskbar's notification area.

Right-click: every installed Tempest app, to open it; "Install more apps…"; Open TempestHome; Quit.
Left-click: show the window. The menu is rebuilt each time it opens, so newly installed apps appear.

The window belongs to Windows Forms (pywebview's backend), so everything here runs on its thread.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from tempesthome import APP_NAME
from tempesthome.core.paths import resource

log = logging.getLogger(__name__)
HEAD, TEXT = 63, 255


class Tray:
    def __init__(self, keep_running: Callable[[], bool], open_page: Callable[[str], None],
                 installed: Callable[[], list[dict]], launch: Callable[[str], None], desktop: Any = None) -> None:
        self._keep_running = keep_running
        self._open_page = open_page
        self._installed = installed
        self._launch = launch
        self._desktop = desktop            # system/desktop.py: while TempestHome is the desktop, opening it shows the desktop
        self._form: Any = None
        self._icon: Any = None
        self._menu: Any = None
        self._quitting = False

    def attach(self, form: Any) -> None:
        self._form = form
        self._run(self._set_up)

    def _run(self, work: Callable[[], None]) -> None:
        if self._form is None or self._form.IsDisposed:
            return
        from System import Action  # provided by pythonnet

        def safe() -> None:
            try:
                work()
            except Exception:
                log.exception("The taskbar icon failed")
        self._form.BeginInvoke(Action(safe))

    def _set_up(self) -> None:
        from System.Drawing import Icon
        from System.Windows.Forms import ContextMenuStrip, NotifyIcon
        self._icon = NotifyIcon()
        self._icon.Icon = Icon(str(resource("ui", "icon.ico")))
        self._icon.Text = APP_NAME
        self._menu = ContextMenuStrip()
        self._menu.Opening += lambda *_: self._fill_menu()
        self._fill_menu()
        self._icon.ContextMenuStrip = self._menu
        self._icon.MouseClick += self._clicked
        self._form.FormClosing += self._closing
        self._icon.Visible = True

    def _fill_menu(self) -> None:
        from System.Windows.Forms import ToolStripSeparator
        items = self._menu.Items
        items.Clear()
        try:
            apps = self._installed()
        except Exception:
            log.exception("Reading the installed apps failed")
            apps = []
        if apps:
            for app in apps:
                entry = items.Add(f"Open {app['name']}")
                entry.Click += (lambda app_id: (lambda *_: self._start(app_id)))(app["id"])
        else:
            entry = items.Add("No Tempest apps installed yet")
            entry.Enabled = False
        items.Add("Install more apps…").Click += lambda *_: self._show("apps")
        items.Add(ToolStripSeparator())
        items.Add(f"Open {APP_NAME}").Click += lambda *_: self._show()
        items.Add("Quit").Click += lambda *_: self._quit()

    def _start(self, app_id: str) -> None:
        try:
            self._launch(app_id)
        except Exception as problem:  # noqa: BLE001 - shown to the user, never fatal
            self.notify(APP_NAME, str(problem))

    def _clicked(self, _: Any, event: Any) -> None:
        from System.Windows.Forms import MouseButtons
        if event.Button == MouseButtons.Left:
            self._show()

    def _closing(self, _: Any, event: Any) -> None:
        from System.Windows.Forms import CloseReason
        # Only the user closing the window is meant. Windows must always be able to shut down.
        if event.CloseReason == CloseReason.UserClosing and self._keep_running() and not self._quitting:
            event.Cancel = True
            self._form.Hide()
        elif not event.Cancel and self._icon is not None:
            self._icon.Visible = False
            self._icon.Dispose()
            self._icon = None

    def show(self) -> None:
        self._run(self._show)

    def _show(self, page: str | None = None) -> None:
        from System.Windows.Forms import FormWindowState
        if self._desktop is not None and self._desktop.on:
            self._form.Show()
            self._desktop.reveal()
            if page:
                self._open_page(page)
            return
        self._form.Show()
        if self._form.WindowState == FormWindowState.Minimized:
            self._form.WindowState = FormWindowState.Normal
        self._form.Activate()
        if page:
            self._open_page(page)

    def quit(self) -> bool:
        """Ends TempestHome from another thread. False if the window was never shown (nothing to close yet)."""
        if self._form is None:
            return False
        self._run(self._quit)
        return True

    def _quit(self) -> None:
        self._quitting = True
        self._form.Close()

    def notify(self, head: str, text: str) -> None:
        if self._icon is None:
            return

        def work() -> None:
            from System.Windows.Forms import ToolTipIcon
            self._icon.ShowBalloonTip(8000, _short(head, HEAD), _short(text, TEXT), getattr(ToolTipIcon, "None"))
        self._run(work)


def _short(text: str, length: int) -> str:
    return text if len(text) <= length else text[:length - 1].rstrip() + "…"
