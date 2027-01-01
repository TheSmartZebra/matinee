"""A window of the system's own web view (WebKitGTK, part of most GNOME-like desktops), for a Linux without a Chromium-like browser.

It runs as a small program of its own and calls the system's libraries directly, so nothing has to be installed or shipped.
It gives up, and the normal browser is used, when the library is missing or can't play the films' kind of video."""
import ctypes as C
import json
import os
import select
import subprocess
import sys
import threading
import urllib.parse

from . import media

PLACE = media.ROOT / "window.json"
PROBE = b"""<body><script>document.title = document.createElement('video').canPlayType('video/mp4; codecs="avc1.64001f, mp4a.40.2"') ? 'yes' : 'no'</script>"""


def start(url):
    """The window's process once it is really showing, or None."""
    p = media.popen([sys.executable, "-X", "utf8", "-m", "matinee.gtk"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=media.BUNDLE)
    try:
        p.stdin.write(url.encode() + b"\n")   # not as an argument: other people on this computer can read those
        p.stdin.flush()   # it stays open: "show" brings the window forward later
        if select.select([p.stdout], [], [], 15)[0] and p.stdout.readline() == b"ok\n":
            return p
    except OSError:
        pass
    p.kill()
    p.wait()
    return None


def present(p):
    """Bring that window forward. False when it is gone, or isn't one of these."""
    try:
        p.stdin.write(b"show\n")
        p.stdin.flush()
        return p.poll() is None
    except (AttributeError, OSError, ValueError):
        return False


def main():
    url = sys.stdin.readline().strip()
    origin = url.split("#")[0]
    try:
        web = next(lib for n in ("libwebkit2gtk-4.1.so.0", "libwebkit2gtk-4.0.so.37") if (lib := load(n)))
        gtk, gdk, glib, gobj = C.CDLL("libgtk-3.so.0"), C.CDLL("libgdk-3.so.0"), C.CDLL("libglib-2.0.so.0"), C.CDLL("libgobject-2.0.so.0")
    except (StopIteration, OSError):
        return 3
    P, S, I = C.c_void_p, C.c_char_p, C.c_int

    def fn(lib, name, res, *args):
        f = getattr(lib, name)
        f.restype, f.argtypes = res, args
        return f
    keep = []

    def on(obj, signal, res, args, call):
        cb = C.CFUNCTYPE(res, *args)(call)
        keep.append(cb)
        fn(gobj, "g_signal_connect_data", C.c_ulong, P, S, P, P, P, I)(obj, signal, C.cast(cb, P), None, None, 0)

    fn(glib, "g_set_prgname", None, S)(b"matinee")   # what desktops match with matinee.desktop, for the name and icon
    fn(glib, "g_set_application_name", None, S)(b"Matinee")
    fn(gdk, "gdk_set_program_class", None, S)(b"Matinee")
    if not fn(gtk, "gtk_init_check", I, P, P)(None, None):
        return 3
    win = fn(gtk, "gtk_window_new", P, I)(0)
    fn(gtk, "gtk_window_set_title", None, P, S)(win, b"Matinee")
    fn(gtk, "gtk_window_set_icon_name", None, P, S)(win, b"matinee")
    try:
        w, h, big = json.loads(PLACE.read_text())
        w, h = min(8000, max(760, int(w))), min(8000, max(520, int(h)))
    except (OSError, ValueError, TypeError):
        w, h, big = 1360, 900, False
    fn(gtk, "gtk_window_set_default_size", None, P, I, I)(win, w, h)
    fn(gtk, "gtk_widget_set_size_request", None, P, I, I)(win, 760, 520)
    if big:
        fn(gtk, "gtk_window_maximize", None, P)(win)

    ctx = fn(web, "webkit_web_context_new_ephemeral", P)()   # nothing about films is kept in a browser's store
    try:   # the second player of "Watch edited" starts by itself, so films may play without a click on each player
        rules = fn(web, "webkit_website_policies_new_with_policies", P, S, I, P)(b"autoplay", 0, None)
        kind = fn(web, "webkit_web_view_get_type", C.c_size_t)()
        view = fn(gobj, "g_object_new", P, C.c_size_t, S, P, S, P, P)(kind, b"web-context", ctx, b"website-policies", rules, None)
    except AttributeError:   # WebKitGTK before 2.30
        view = fn(web, "webkit_web_view_new_with_context", P, P)(ctx)
    fn(gtk, "gtk_container_add", None, P, P)(win, view)
    get_title, load_uri = fn(web, "webkit_web_view_get_title", S, P), fn(web, "webkit_web_view_load_uri", None, P, S)
    quit_, code = fn(gtk, "gtk_main_quit", None), [0]
    state = {"asked": False}

    def titled(*_):
        t = get_title(view)
        if state["asked"] or t not in (b"yes", b"no"):
            return
        state["asked"] = True
        if t == b"no":
            code[0] = 3
            return quit_()
        load_uri(view, url.encode())
        fn(gtk, "gtk_widget_show_all", None, P)(win)
        fn(gtk, "gtk_window_present", None, P)(win)
        print("ok", flush=True)
        threading.Thread(target=listen, daemon=True).start()

    def forward(_):
        fn(gtk, "gtk_window_present_with_time", None, P, C.c_uint32)(win, 0)
        return 0
    later = C.CFUNCTYPE(I, P)(forward)

    def listen():
        for line in sys.stdin:
            if line == "show\n":
                fn(glib, "g_idle_add", C.c_uint, P, P)(C.cast(later, P), None)

    def outside(uri):
        if urllib.parse.urlsplit(uri).scheme in ("http", "https"):
            subprocess.Popen(["xdg-open", uri], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def policy(_v, decision, kind, _d):
        if kind not in (0, 1):   # 0 going to a page, 1 opening a new window, 2 a file's answer
            return 0
        act = fn(web, "webkit_navigation_policy_decision_get_navigation_action", P, P)(decision)
        req = fn(web, "webkit_navigation_action_get_request", P, P)(act)
        uri = (fn(web, "webkit_uri_request_get_uri", S, P)(req) or b"").decode()
        if kind == 0 and (uri.startswith(origin) or not state["asked"]):
            return 0
        fn(web, "webkit_policy_decision_ignore", None, P)(decision)
        if not uri.startswith(origin):
            outside(uri)
        return 1

    editable = fn(web, "webkit_hit_test_result_context_is_editable", I, P)
    selected = fn(web, "webkit_hit_test_result_context_is_selection", I, P)

    def closing(*_):
        a, b = I(), I()
        fn(gtk, "gtk_window_get_size", None, P, P, P)(win, C.byref(a), C.byref(b))
        try:
            PLACE.write_text(json.dumps([a.value, b.value, bool(fn(gtk, "gtk_window_is_maximized", I, P)(win))]))
        except OSError:
            pass
        return 0

    on(view, b"notify::title", None, (P, P, P), titled)
    on(view, b"decide-policy", I, (P, P, I, P), policy)
    on(view, b"context-menu", I, (P, P, P, P, P), lambda _v, _m, _e, hit, _d: int(not (editable(hit) or selected(hit))))   # "Reload" and "Inspect" are a browser's
    on(view, b"web-process-terminated", None, (P, I, P), lambda *_: load_uri(view, url.encode()))
    on(win, b"delete-event", I, (P, P, P), closing)
    on(win, b"destroy", None, (P, P), lambda *_: quit_())
    fn(web, "webkit_web_view_load_html", None, P, S, S)(view, PROBE, None)
    fn(gtk, "gtk_main", None)()
    return code[0]


def load(name):
    try:
        return C.CDLL(name)
    except OSError:
        return None


if __name__ == "__main__":
    os._exit(main())   # the libraries' own clean-up at exit is slow and has nothing to save
