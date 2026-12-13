"""The window side of the Web app (P219, P231), behind one small interface.

The Web app's root service (thinclient-web-ctl) starts and stops the Web browser itself (a systemd unit) and never
talks to the compositor except through this interface:

    show_desk()     hide the Web window (its pages stay) and give the Desk the keyboard (another app on the Desk bar,
                    a Desk menu, the wipe, a support request)
    show_web(top)   show the Web window under the Desk bar (the Desk's "Web" button); top: the bar's height in the
                    screen's pixels, as the Desk measured it
    web_running()   whether a Web window exists, shown or hidden
    web_shown()     whether a Web window is on the screen
    web_focused()   whether a Web window has the keyboard (the idle time counts input there only)
    users(web_uid, kiosk_uid)   whose windows are whose (the root service tells it once, at its start)
    sandbox_socket(path, gid)   the Web browser's own Wayland socket, with a security context; returns what keeps it
                    accepting (close it at the wipe), or None where the compositor has none
    watch(web_uid, kiosk_uid, stop)   keep every window where it belongs, for as long as the service runs
    show_personal() / end_personal()  P236: the personal profile's workspace and its "Personal" bar, shown at its start
                    and taken away at its end (thinclient-profile-ctl)

The compositor in use is named in /etc/thinclient/build.json ("compositor"), written when the image is built:

- sway (owner, 11 December 2026; P231, owner, 12 December 2026): one workspace, "desk". The Desk's window fills the
  screen; the Web window floats above it, under the Desk bar (x 0, y the bar's height, the screen's width, the rest
  of its height), and is hidden in sway's scratchpad while another app is in front, so its pages stay. sway never
  draws a floating window over a full-screen one, so with the Web app the Desk runs as an app window (the kiosk
  launcher's --app; a full-screen kiosk window that leaves full screen shows Chromium's tabs and address bar) and is
  kept out of full screen; any other kiosk window (a page the Desk opened in a new window) is made full screen, so it
  shows no browser bars either, as a new tab of the full-screen kiosk did before. Driven over sway's IPC socket (the
  i3 IPC protocol), as root, from this module only.
- cage, the kiosk's compositor until P219 (retired 11 December 2026), shows one window only and cannot switch: an image
  that names it reports the Web app as unavailable, and the Desk shows no "Web" button.

Written with AI assistance (Claude).
"""
import glob
import json
import math
import os
import select
import socket
import struct
import threading
import time

import tcwayland

SWAYSOCK = os.environ.get('THINCLIENT_SWAYSOCK', '/run/thinclient-sway/ipc.sock')   # thinclient-kiosk.service
DESK = 'desk'               # the Desk's workspace (sway config)
PERSONAL = 'personal'       # P236: the personal profile's own workspace, with the "Personal" bar (sway config)
PERSONAL_USER = 'tcpersonal'
SCRATCH = '__i3_scratch'    # sway's scratchpad, where a hidden Web window waits
IPC_MAGIC = b'i3-ipc'
RUN_COMMAND, GET_WORKSPACES, SUBSCRIBE, GET_OUTPUTS, GET_TREE = 0, 1, 2, 3, 4
# The Desk bar's height in the screen's pixels (CSS pixels times the page's devicePixelRatio), as the Desk reports it
# with "Web". Until it does: the Desk bar's 44 CSS pixels at the default display_scale 1.0. A report outside the range
# is refused by the helper and clamped here.
TOP_DEFAULT, TOP_MIN, TOP_MAX = 44, 24, 400
REPLACE_SECONDS = 0.5     # how long after a refused full screen the Web window is placed once more
IPC_MAX = 16 * 1024 * 1024


class NotAvailable(RuntimeError):
    """The compositor cannot show a second window."""


class Compositor:
    name = 'none'
    supports_web = False

    def show_desk(self):
        """Bring the Desk to the front. Never fails: at worst the Desk is already the only window."""

    def show_web(self):
        raise NotAvailable(f'{self.name} cannot show the Web window')

    def web_running(self):
        return False

    def web_shown(self):
        return False

    def web_focused(self):
        return False

    def users(self, web_uid, kiosk_uid):
        """Nothing to tell: one window only."""

    def sandbox_socket(self, path, gid):
        return None

    def watch(self, web_uid, kiosk_uid, stop):
        """Nothing to watch: one window only."""

    def show_personal(self):
        raise NotAvailable(f'{self.name} cannot show the personal profile')

    def end_personal(self):
        """Nothing to take away."""


class Cage(Compositor):
    """cage (P166, retired 11 December 2026): one full-screen window, no way to switch from outside. The Web app stays
    off with it."""
    name = 'cage'


class IpcError(RuntimeError):
    """sway does not answer, or answered something this module cannot read."""


class SwayIPC:
    """One connection to sway's IPC socket (i3 IPC: "i3-ipc", payload length, message type, JSON payload)."""

    def __init__(self, path=None, timeout=5.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(path or SWAYSOCK)
        except OSError as exc:
            self.sock.close()
            raise IpcError(f'sway does not answer ({exc.__class__.__name__})') from None

    def _read(self, size):
        data = b''
        while len(data) < size:
            chunk = self.sock.recv(size - len(data))
            if not chunk:
                raise IpcError('sway closed the connection')
            data += chunk
        return data

    def send(self, kind, payload=''):
        body = payload.encode('utf-8')
        self.sock.sendall(IPC_MAGIC + struct.pack('=II', len(body), kind) + body)

    def receive(self):
        """(type, decoded JSON). Events have the high bit of the type set."""
        try:
            head = self._read(len(IPC_MAGIC) + 8)
            if head[:len(IPC_MAGIC)] != IPC_MAGIC:
                raise IpcError('not a sway IPC answer')
            size, kind = struct.unpack('=II', head[len(IPC_MAGIC):])
            if size > IPC_MAX:
                raise IpcError('sway sent an answer too large to read')
            return kind, json.loads(self._read(size).decode('utf-8'))
        except (OSError, ValueError) as exc:
            raise IpcError(f'sway did not answer ({exc.__class__.__name__})') from None

    def request(self, kind, payload=''):
        try:
            self.send(kind, payload)
        except OSError as exc:
            raise IpcError(f'sway did not take the request ({exc.__class__.__name__})') from None
        while True:
            got, answer = self.receive()
            if got == kind:
                return answer

    def wait(self, seconds):
        """Whether something arrived within seconds (an event is then read whole, with the normal time limit)."""
        try:
            return bool(select.select([self.sock], [], [], seconds)[0])
        except (OSError, ValueError):
            raise IpcError('the sway connection is closed') from None

    def close(self):
        self.sock.close()


def owner_uid(pid, proc='/proc'):
    """The user a process runs as (its /proc entry's owner), or None when it is gone."""
    try:
        return os.stat(f'{proc}/{int(pid)}').st_uid
    except (OSError, ValueError, TypeError):
        return None


def wayland_display(runtime):
    """sway's main Wayland socket in the kiosk user's runtime folder (wayland-1 as a rule; sway avoids wayland-0)."""
    for path in sorted(glob.glob(os.path.join(runtime, 'wayland-*'))):
        if not path.endswith('.lock') and os.path.exists(path + '.lock'):
            return path
    return None


def user_uid(name):
    """A user's id, or None when the image has no such user."""
    try:
        import pwd
        return pwd.getpwnam(name).pw_uid
    except (ImportError, KeyError):
        return None


def clamp_top(top):
    """The Desk bar's height as given (an integer number of screen pixels), within TOP_MIN to TOP_MAX."""
    if not isinstance(top, int) or isinstance(top, bool):
        return None
    return max(TOP_MIN, min(TOP_MAX, top))


class Sway(Compositor):
    """sway (owner, 11 December 2026; P231, owner, 12 December 2026): the Desk's window fills the one workspace; the
    Web browser's windows float above it under the Desk bar, or wait in the scratchpad. Every call is a short IPC
    request; when sway is not running (between kiosk starts) show_desk does nothing and show_web says the Web app
    cannot be shown. Which window is whose comes from the user its program runs as (sway reads the process from the
    socket, so a program cannot pretend), never from its title or app id."""
    name = 'sway'
    supports_web = True

    def __init__(self, socket_path=None, connect=None, proc='/proc', runtime=None):
        self.socket_path = socket_path or SWAYSOCK
        self.connect = connect or (lambda: SwayIPC(self.socket_path))
        self.proc = proc
        self.runtime = runtime          # the kiosk user's runtime folder (/run/user/<uid>); found when None
        self.web_uid = self.kiosk_uid = None
        # P236: the personal profile's windows, by its user (both services' watches must know it, or a personal window
        # would be closed as a stranger's)
        self.personal_uid = user_uid(PERSONAL_USER)
        self.top = TOP_DEFAULT          # the Desk bar's height, in screen pixels (the Desk's last report)
        self.shown = False              # whether the Web window belongs on the screen (a new one is placed so)
        # runs a call a moment later, off the event loop (tests run it at once)
        self.later = lambda seconds, call: threading.Timer(seconds, call).start()

    def users(self, web_uid, kiosk_uid):
        self.web_uid, self.kiosk_uid = web_uid, kiosk_uid

    def command(self, text):
        ipc = self.connect()
        try:
            answer = ipc.request(RUN_COMMAND, text)
        finally:
            ipc.close()
        failed = [a.get('error', 'refused') for a in answer if isinstance(a, dict) and not a.get('success')]
        if failed:
            raise IpcError('sway refused: ' + '; '.join(str(f) for f in failed)[:200])
        return answer

    def _query(self, kind):
        ipc = self.connect()
        try:
            return ipc.request(kind)
        finally:
            ipc.close()

    # ---------- what is on the screen ----------

    def views(self):
        """Every window: {'id', 'pid', 'uid', 'app_id', 'workspace', 'focused', 'fullscreen', 'app'}, oldest first;
        app: Chromium's app windows (app id "chrome-..."), the Desk's own window when the Web app is on."""
        try:
            tree = self._query(GET_TREE)
        except IpcError:
            return []
        out, stack = [], [(tree, None)]
        while stack:
            node, ws = stack.pop()
            if node.get('type') == 'workspace':
                ws = node.get('name')
            if node.get('pid') and isinstance(node.get('id'), int):
                out.append({'id': node['id'], 'pid': node.get('pid'), 'uid': owner_uid(node.get('pid'), self.proc),
                            'app_id': str(node.get('app_id') or ''), 'workspace': ws,
                            'focused': bool(node.get('focused')), 'fullscreen': bool(node.get('fullscreen_mode')),
                            'app': str(node.get('app_id') or '').startswith('chrome-')})
            for child in reversed(node.get('nodes', []) + node.get('floating_nodes', [])):
                stack.append((child, ws))
        return sorted(out, key=lambda v: v['id'])

    def _web(self, views=None):
        return [v for v in (self.views() if views is None else views)
                if self.web_uid is not None and v['uid'] == self.web_uid]

    def desk_window(self, views=None):
        """The Desk's own window: the kiosk user's oldest (the kiosk browser's first window, made at sway's start)."""
        kiosk = [v for v in (self.views() if views is None else views)
                 if self.kiosk_uid is not None and v['uid'] == self.kiosk_uid]
        return kiosk[0] if kiosk else None

    def web_running(self):
        return bool(self._web())

    def web_shown(self):
        return any(v['workspace'] != SCRATCH for v in self._web())

    def web_focused(self):
        return any(v['focused'] for v in self._web())

    def area(self):
        """Where the Web window goes, relative to the Desk's workspace: (y, width, height) in sway's pixels. The Desk
        bar's height is in the screen's pixels; sway's are those divided by the screen's scale."""
        width = height = None
        output, scale = None, 1.0
        try:
            for ws in self._query(GET_WORKSPACES):
                if ws.get('name') == DESK:
                    rect = ws.get('rect') or {}
                    width, height, output = rect.get('width'), rect.get('height'), ws.get('output')
            for out in self._query(GET_OUTPUTS):
                if out.get('name') == output and isinstance(out.get('scale'), (int, float)) and out['scale'] > 0:
                    scale = float(out['scale'])
        except IpcError:
            pass
        if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
            return None
        top = min(math.ceil(self.top / scale), height - 1)
        return top, width, height - top

    def _web_commands(self, view, show, area):
        """The commands that put one Web window where it belongs: floating, never full screen, under the Desk bar;
        shown (with the keyboard) or in the scratchpad."""
        c = f"[con_id={view['id']}]"
        cmds = []
        if view['fullscreen']:
            cmds.append(f'{c} fullscreen disable')
        if show and view['workspace'] == SCRATCH:
            cmds.append(f'{c} scratchpad show')
        elif show and view['workspace'] != DESK:
            cmds.append(f'{c} move container to workspace {DESK}')
        cmds.append(f'{c} floating enable')
        if area:
            top, width, height = area
            cmds += [f'{c} resize set width {width} px height {height} px', f'{c} move position 0 {top}']
        if not show and view['workspace'] != SCRATCH:
            cmds.append(f'{c} move scratchpad')
        return cmds

    # ---------- the interface ----------

    def show_desk(self):
        """The Web windows go to the scratchpad; sway then gives the keyboard to the window under them (the Desk).
        Nothing else is focused here: focusing past a full-screen kiosk window would end its full screen."""
        self.shown = False
        try:
            cmds = [f"[con_id={v['id']}] move scratchpad" for v in self._web() if v['workspace'] != SCRATCH]
            if cmds:
                self.command('; '.join(cmds))
        except IpcError:
            pass                        # no sway (the kiosk is starting): the Desk is all there is

    def show_web(self, top=None):
        top = clamp_top(top)
        if top is not None:
            self.top = top
        self.shown = True
        try:
            self._query(GET_WORKSPACES)             # sway is there (the browser may still be starting)
            web = self._web()
            area = self.area()
            cmds = []
            for view in web:
                cmds += self._web_commands(view, True, area)
            if web:
                cmds.append(f"[con_id={web[-1]['id']}] focus")      # the newest: a site's second window, if open
            if cmds:
                self.command('; '.join(cmds))
        except IpcError as exc:
            raise NotAvailable(str(exc)) from None

    def sandbox_socket(self, path, gid):
        runtime = self.runtime
        if runtime is None:
            import pwd
            runtime = f'/run/user/{pwd.getpwnam("kiosk").pw_uid}'
        display = wayland_display(runtime)
        if not display:
            raise NotAvailable('sway\'s Wayland socket is not there')
        try:
            return tcwayland.create_listener(display, path, gid, instance_id=str(int(time.time())))
        except tcwayland.WaylandError as exc:
            raise NotAvailable(str(exc)) from None

    def place(self, container, web_uid, kiosk_uid):
        """Where a new window belongs, by the user its program runs as: the Web user's float under the Desk bar, shown
        or hidden as the Web app is, and never full screen (the Desk bar must stay reachable); the kiosk's Desk
        window fills the workspace (out of full screen when it is an app window, so the Web window can float above
        it); any other kiosk window beside an app-window Desk is made full screen (no browser bars); anything else is
        closed."""
        cid = container.get('id')
        uid = owner_uid(container.get('pid'), self.proc)
        if not isinstance(cid, int):
            return None
        c = f'[con_id={cid}]'
        if self.personal_uid is not None and uid == self.personal_uid:
            # P236: on its own workspace, as tabs (one window per tab title), never full screen (the bar stays)
            cmd = (f'{c} move container to workspace {PERSONAL}; {c} fullscreen disable; {c} floating disable; '
                   f'{c} layout tabbed; {c} focus')
        elif uid == web_uid:
            view = {'id': cid, 'workspace': None, 'fullscreen': bool(container.get('fullscreen_mode'))}
            cmds = self._web_commands(view, self.shown, self.area())
            if self.shown:
                cmds.append(f'{c} focus')
            cmd = '; '.join(cmds)
        elif uid == kiosk_uid:
            cmd = f'{c} move container to workspace {DESK}'
            desk = self.desk_window()
            if desk is None or desk['id'] == cid:           # the Desk's own window
                if str(container.get('app_id') or '').startswith('chrome-'):
                    cmd += f'; {c} floating disable; {c} fullscreen disable'
            elif desk['app']:                               # a page the Desk opened in a new window
                cmd += f'; {c} fullscreen enable'
        else:
            cmd = f'{c} kill'
        try:
            self.command(cmd)
        except IpcError:
            pass
        return cmd

    def refuse_fullscreen(self, container, web_uid, kiosk_uid):
        """A window asked for full screen: a Web window never gets it (it is placed again under the Desk bar); the
        Desk's app window neither (the Web window could not float above it). Returns the command, or None."""
        cid = container.get('id')
        if not isinstance(cid, int) or not container.get('fullscreen_mode'):
            return None
        uid = owner_uid(container.get('pid'), self.proc)
        if self.personal_uid is not None and uid == self.personal_uid:
            cmd = f'[con_id={cid}] fullscreen disable'
            try:
                self.command(cmd)
            except IpcError:
                pass
            return cmd
        if uid == web_uid:
            self.settle(container, web_uid, kiosk_uid)
            return self.place(container, web_uid, kiosk_uid)
        if uid == kiosk_uid:
            desk = self.desk_window()
            if desk and desk['id'] == cid and desk['app']:
                cmd = f'[con_id={cid}] fullscreen disable'
                try:
                    self.command(cmd)
                except IpcError:
                    pass
                return cmd
        return None

    def settle(self, container, web_uid, kiosk_uid):
        """A Web window is placed once more a moment later: Chromium sets its own size again just after it opens and
        after it leaves full screen, and sway keeps what a floating window's program asks for (seen in the virtual PC,
        12 December 2026: a new Web window 640 by 800, and as high as the screen after a refused full screen)."""
        again = {'id': container.get('id'), 'pid': container.get('pid')}
        self.later(REPLACE_SECONDS, lambda: self._place_quietly(again, web_uid, kiosk_uid))

    def _place_quietly(self, container, web_uid, kiosk_uid):
        try:
            self.place(container, web_uid, kiosk_uid)
        except (IpcError, OSError):
            pass

    def show_personal(self):
        """P236: the personal workspace in front and the "Personal" bar shown (the Desk's workspace stays behind it,
        signed out)."""
        try:
            self.command(f'workspace {PERSONAL}; bar personal mode dock')
        except IpcError as exc:
            raise NotAvailable(str(exc)) from None

    def end_personal(self):
        try:
            self.command(f'bar personal mode invisible; workspace {DESK}')
        except IpcError:
            pass                    # no sway: the kiosk is starting again anyway

    def sweep(self, web_uid, kiosk_uid):
        """Every window already there is placed as if it were new: windows made while the watch was not connected
        (sway and the kiosk browser start together, and a kiosk restart starts both again; seen in the virtual PC,
        12 December 2026: the Desk stayed full screen)."""
        return [self.place({'id': v['id'], 'pid': v['pid'], 'app_id': v['app_id'],
                            'fullscreen_mode': 1 if v['fullscreen'] else 0}, web_uid, kiosk_uid) for v in self.views()]

    def watch(self, web_uid, kiosk_uid, stop, retry_seconds=2):
        """Follow sway's window events: place every new window, and refuse full screen where it does not belong.
        Reconnects after a kiosk restart; returns when stop is set."""
        self.users(web_uid, kiosk_uid)
        while not stop.is_set():
            ipc = None
            try:
                ipc = self.connect()
                if not ipc.request(SUBSCRIBE, json.dumps(['window'])).get('success'):
                    raise IpcError('sway refused the subscription')
                self.sweep(web_uid, kiosk_uid)
                while not stop.is_set():
                    if not ipc.wait(1.0):
                        continue
                    kind, event = ipc.receive()
                    if not kind & 0x80000000 or not isinstance(event, dict):
                        continue
                    con = event.get('container') or {}
                    if event.get('change') == 'new':
                        if self.place(con, web_uid, kiosk_uid) and owner_uid(con.get('pid'), self.proc) == web_uid:
                            self.settle(con, web_uid, kiosk_uid)
                    elif event.get('change') == 'fullscreen_mode':
                        self.refuse_fullscreen(con, web_uid, kiosk_uid)
            except IpcError:
                pass
            finally:
                if ipc is not None:
                    ipc.close()
            stop.wait(retry_seconds)


COMPOSITORS = {'cage': Cage, 'sway': Sway}


def for_build(build):
    """The interface for the compositor this image was built with (build.json); cage (no Web app) when it names none,
    as an image built before P219 does."""
    return COMPOSITORS.get((build or {}).get('compositor') or 'cage', Compositor)()


def from_file(path='/etc/thinclient/build.json'):
    try:
        with open(path, encoding='utf-8') as handle:
            return for_build(json.load(handle))
    except (OSError, ValueError):
        return Cage()
