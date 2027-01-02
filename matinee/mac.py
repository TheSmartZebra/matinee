"""The window on a Mac: a real app with its own menu, showing the same page as everywhere else."""
import json
import threading
import time

from AppKit import (NSAlert, NSAlertFirstButtonReturn, NSApplication, NSApplicationActivationPolicyRegular, NSBackingStoreBuffered, NSColor, NSMenu, NSMenuItem,
                    NSOpenPanel, NSPasteboardURLReadingFileURLsOnlyKey, NSSavePanel, NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable, NSWindowStyleMaskResizable, NSWindowStyleMaskTitled, NSWorkspace)
from Foundation import NSURL, NSMakeRect, NSObject, NSProcessInfo, NSRunLoop, NSRunLoopCommonModes, NSTimer, NSURLRequest
from PyObjCTools import AppHelper
from WebKit import WKWebView, WKWebViewConfiguration

from . import media, window as shared

LOCAL = ("127.0.0.1",)
KEEP = ("WKMenuItemIdentifierCopy", "WKMenuItemIdentifierPaste", "WKMenuItemIdentifierLookUp", "WKMenuItemIdentifierTranslate")
AWAKE = 0x00FFFFFF   # started by the person and not finished: no nap for the app, no sleep for the Mac


class Page(WKWebView):
    """The web view, without what gives a browser away"""
    def willOpenMenu_withEvent_(self, menu, event):
        for i in list(menu.itemArray()):
            name = str(i.identifier() or "")
            if name.startswith("WKMenuItem") and name not in KEEP:   # Reload, Back, Inspect, Download ...
                menu.removeItem_(i)

    def performDragOperation_(self, info):
        found = info.draggingPasteboard().readObjectsForClasses_options_([NSURL], {NSPasteboardURLReadingFileURLsOnlyKey: True})
        if not found:
            return False
        # The page can't see where a file lies, so it is told here
        self.evaluateJavaScript_completionHandler_(f"document.body.classList.remove('drop'); take({json.dumps(str(found[0].path()))})", None)
        return True


def choose(save, where):
    """The Mac's own Open and Save windows. They must run on the main thread; the server's thread waits here."""
    got, done = [""], threading.Event()

    def go():
        try:
            p = NSSavePanel.savePanel() if save else NSOpenPanel.openPanel()
            folder, _, name = where.rpartition("/") if save else (where, "", "")
            p.setDirectoryURL_(NSURL.fileURLWithPath_(folder or "/"))
            p.setAllowedFileTypes_(["mp4", "mkv"] if save else [e[1:] for e in media.EXTS])
            if save:
                p.setNameFieldStringValue_(name)
                p.setMessage_("Nothing is replaced: if that name is taken, the new film gets a number.")
            if p.runModal() == 1 and p.URL():
                got[0] = str(p.URL().path())
        finally:
            done.set()
    AppHelper.callAfter(go)
    done.wait()
    return got[0]


class Delegate(NSObject):
    def applicationShouldTerminateAfterLastWindowClosed_(self, app):
        return True

    def applicationShouldTerminate_(self, app):
        if not self.jobs.busy():
            return 1
        a = NSAlert.alloc().init()
        a.setMessageText_("Matinee is still working.")
        a.setInformativeText_("If you quit now, this step stops. Going through a film carries on from there next time; anything else starts again. Your choices are kept.")
        a.addButtonWithTitle_("Keep Working")
        a.addButtonWithTitle_("Quit")
        if a.runModal() == NSAlertFirstButtonReturn:
            self.window.makeKeyAndOrderFront_(None)
            return 0
        self.jobs.halt.set()
        self.window.orderOut_(None)
        self.leaving = time.time() + 20   # tick_ answers as soon as the step has stopped, so no helper program is left running
        return 2

    def application_openFiles_(self, app, files):
        """A film dropped on the icon, or opened with Matinee"""
        shared.FILMS.put(str(files[0]))
        app.replyToOpenOrPrint_(0)

    def tick_(self, timer):
        """Once a second: progress on the Dock icon, and the Mac stays awake while a film is being made"""
        app, v = NSApplication.sharedApplication(), self.jobs.view()
        if shared.SHOW.is_set():   # a second copy was started
            shared.SHOW.clear()
            self.window.makeKeyAndOrderFront_(None)
            app.activateIgnoringOtherApps_(True)
        busy = bool(v and v["state"] == "running")
        if shared.QUIT.is_set() and not busy:
            shared.QUIT.clear()
            app.terminate_(None)
            return
        if self.leaving and (not busy or time.time() > self.leaving):
            self.leaving = 0
            app.replyToApplicationShouldTerminate_(True)
            return
        app.dockTile().setBadgeLabel_(f"{int(v['part'] * 100)}%" if busy else None)
        if busy and not self.awake:
            self.awake = NSProcessInfo.processInfo().beginActivityWithOptions_reason_(AWAKE, "Working on a film")
        elif not busy and self.awake:
            NSProcessInfo.processInfo().endActivity_(self.awake)
            self.awake = None
            if not app.isActive():
                app.requestUserAttention_(10)   # the icon jumps once

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        self.window.makeKeyAndOrderFront_(None)
        return True

    # Links to other sites open in the person's own browser
    def webView_decidePolicyForNavigationAction_decisionHandler_(self, view, action, decide):
        url = action.request().URL()
        if url.scheme() in ("http", "https") and url.host() not in LOCAL:
            NSWorkspace.sharedWorkspace().openURL_(url)
            decide(0)
        else:
            decide(1)

    def webView_createWebViewWithConfiguration_forNavigationAction_windowFeatures_(self, view, conf, action, features):
        url = action.request().URL()
        if url.scheme() in ("http", "https"):
            NSWorkspace.sharedWorkspace().openURL_(url)
        return None

    def webViewWebContentProcessDidTerminate_(self, view):
        view.reload()


def menu(app):
    bar = NSMenu.alloc().init()

    def add(title, items):
        top, m = NSMenuItem.alloc().init(), NSMenu.alloc().initWithTitle_(title)
        for it in items:
            if it is None:
                m.addItem_(NSMenuItem.separatorItem())
                continue
            i = m.addItemWithTitle_action_keyEquivalent_(*it[:3])
            if len(it) > 3:
                i.setKeyEquivalentModifierMask_(it[3])
        top.setSubmenu_(m)
        bar.addItem_(top)
        return m

    cmd, opt, ctrl, shift = 1 << 20, 1 << 19, 1 << 18, 1 << 17
    add("Matinee", [("About Matinee", "orderFrontStandardAboutPanel:", ""), None, ("Hide Matinee", "hide:", "h"), ("Hide Others", "hideOtherApplications:", "h", cmd | opt),
                    ("Show All", "unhideAllApplications:", ""), None, ("Quit Matinee", "terminate:", "q")])
    add("Edit", [("Undo", "undo:", "z"), ("Redo", "redo:", "z", cmd | shift), None, ("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")])
    w = add("Window", [("Minimize", "performMiniaturize:", "m"), ("Zoom", "performZoom:", ""), ("Close", "performClose:", "w"), None, ("Enter Full Screen", "toggleFullScreen:", "f", cmd | ctrl)])
    app.setMainMenu_(bar)
    app.setWindowsMenu_(w)


def window(url, jobs):
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    menu(app)
    d = Delegate.alloc().init()
    d.jobs, d.leaving, d.awake = jobs, 0, None
    shared.CHOOSE = choose
    conf = WKWebViewConfiguration.alloc().init()
    conf.setMediaTypesRequiringUserActionForPlayback_(0)
    conf.preferences().setElementFullscreenEnabled_(True)
    style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
    w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(NSMakeRect(0, 0, 1360, 860), style, NSBackingStoreBuffered, False)
    view = Page.alloc().initWithFrame_configuration_(w.contentView().bounds(), conf)
    view.setUIDelegate_(d)
    view.setNavigationDelegate_(d)
    view.setUnderPageBackgroundColor_(NSColor.windowBackgroundColor())
    w.setContentView_(view)
    w.setTitle_("Matinee")
    w.setMinSize_((760, 520))
    w.setReleasedWhenClosed_(False)
    w.center()
    w.setFrameAutosaveName_("Matinee")
    d.window = w
    app.setDelegate_(d)
    view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url)))
    w.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    t = NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(1.0, d, "tick:", None, True)
    NSRunLoop.currentRunLoop().addTimer_forMode_(t, NSRunLoopCommonModes)   # also while a question is open or the app waits to quit
    app.run()
