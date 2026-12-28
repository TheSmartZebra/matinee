"""The window on a Mac: a real app with its own menu, showing the same page as everywhere else."""
from AppKit import (NSAlert, NSAlertFirstButtonReturn, NSApplication, NSApplicationActivationPolicyRegular, NSBackingStoreBuffered, NSColor, NSMenu, NSMenuItem,
                    NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable, NSWindowStyleMaskResizable, NSWindowStyleMaskTitled, NSWorkspace)
from Foundation import NSURL, NSMakeRect, NSObject, NSURLRequest
from WebKit import WKWebView, WKWebViewConfiguration

LOCAL = ("127.0.0.1",)


class Delegate(NSObject):
    def applicationShouldTerminateAfterLastWindowClosed_(self, app):
        return True

    def applicationShouldTerminate_(self, app):
        if not self.jobs.busy():
            return 1
        a = NSAlert.alloc().init()
        a.setMessageText_("Matinee is still working on a film.")
        a.setInformativeText_("If you quit now, this step stops. What is already done is kept.")
        a.addButtonWithTitle_("Keep Working")
        a.addButtonWithTitle_("Quit")
        if a.runModal() == NSAlertFirstButtonReturn:
            self.window.makeKeyAndOrderFront_(None)
            return 0
        self.jobs.halt.set()
        return 1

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
    d.jobs = jobs
    conf = WKWebViewConfiguration.alloc().init()
    conf.setMediaTypesRequiringUserActionForPlayback_(0)
    conf.preferences().setElementFullscreenEnabled_(True)
    style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
    w = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(NSMakeRect(0, 0, 1360, 860), style, NSBackingStoreBuffered, False)
    view = WKWebView.alloc().initWithFrame_configuration_(w.contentView().bounds(), conf)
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
    app.run()
