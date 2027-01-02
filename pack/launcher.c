/* Matinee.exe: the app's own window on Windows.

   The page is shown by Microsoft's WebView2, a part of Windows 11 and of nearly every Windows 10. The bundled Python runs
   hidden beside it and does the work. The two talk in lines of UTF-8 text over two private pipes (see matinee/window.py):
     from Python:  url <address> | wait | work <-1, or 0 to 100> | open <folder> <*.a;*.b> | save <file>
     to Python:    picked <file, or nothing>; the pipe closing means "the window is gone"
   Fields are separated by tabs. Without WebView2, Python is started alone and finds another app window. */
#define COBJMACROS
#define CINTERFACE
#define _WIN32_WINNT 0x0A00
#include <initguid.h>
#include <windows.h>
#include <commctrl.h>
#include <dwmapi.h>
#include <shellapi.h>
#include <shlobj.h>
#include <shobjidl.h>
#include <stdio.h>
#include <wchar.h>
#include "WebView2.h"
#include <v.h>

#define NAME L"Matinee"
#define CLASS L"MatineeWindow"
enum { WM_LINE = WM_APP + 1, WM_GONE };
enum { START_W = 1360, START_H = 900, MIN_W = 760, MIN_H = 520 };

static wchar_t dir[32768], data[32768], origin[128], *page, *film;   /* film: a path waiting for the page */
static HWND win;
static HANDLE from_py, to_py;
static HBRUSH back;
static BOOL dark, shown, ready, leaving, full, waiting;
static int work = -1, retries;
static LONG normal_style;
static WINDOWPLACEMENT normal_place = {sizeof normal_place};
static UINT taskbar_made;
static ITaskbarList3 *taskbar;
static ICoreWebView2Controller *box;
static ICoreWebView2 *web;

/* --- small helpers --- */

static wchar_t *copy(const wchar_t *s) {
    size_t n = (wcslen(s) + 1) * sizeof *s;
    wchar_t *d = malloc(n);
    return d ? memcpy(d, s, n) : NULL;
}

static void tell(const wchar_t *text) {
    MessageBoxW(win, text, NAME, MB_ICONERROR | MB_OK);
}

static BOOL start_python(BOOL pipes) {
    static wchar_t cmd[33000];
    HANDLE child_in = NULL, child_out = NULL;
    int n = _snwprintf(cmd, 32900, L"\"%ls\\python\\pythonw.exe\" -X utf8 -m matinee", dir);
    if (n < 0 || n > 32700) return FALSE;
    if (pipes) {
        if (!CreatePipe(&child_in, &to_py, NULL, 0) || !CreatePipe(&from_py, &child_out, NULL, 0)) return FALSE;
        SetHandleInformation(child_in, HANDLE_FLAG_INHERIT, HANDLE_FLAG_INHERIT);
        SetHandleInformation(child_out, HANDLE_FLAG_INHERIT, HANDLE_FLAG_INHERIT);
        _snwprintf(cmd + n, 99, L" --window=%llu,%llu", (unsigned long long)(ULONG_PTR)child_in, (unsigned long long)(ULONG_PTR)child_out);
    } else if (film && wcslen(film) < 32700 - n) _snwprintf(cmd + n, 32900 - n, L" \"%ls\"", film);   /* a Windows path has no quotes in it */
    STARTUPINFOW si = {sizeof si};
    PROCESS_INFORMATION pi;
    BOOL ok = CreateProcessW(NULL, cmd, NULL, NULL, pipes, 0, NULL, dir, &si, &pi);
    if (pipes) CloseHandle(child_in), CloseHandle(child_out);
    if (ok) CloseHandle(pi.hThread), CloseHandle(pi.hProcess);
    return ok;
}

static void missing(void) {
    tell(L"Matinee couldn't start because some of its files are missing.\nPlease install it again.");
}

/* No WebView2, or it is broken: Python opens an app window of Edge, Chrome or Brave instead. */
static void without_webview(void) {
    if (leaving) return;
    leaving = TRUE;
    if (to_py) CloseHandle(to_py), to_py = NULL;
    if (win) DestroyWindow(win), win = NULL;
    if (!start_python(FALSE)) missing();
}

/* --- talking with Python --- */

static void say(const wchar_t *word, const wchar_t *rest) {
    static char out[4 * 32768 + 64];
    if (!to_py) return;
    int n = WideCharToMultiByte(CP_UTF8, 0, word, -1, out, 32, NULL, NULL) - 1;
    out[n++] = '\t';
    int m = WideCharToMultiByte(CP_UTF8, 0, rest, -1, out + n, 4 * 32768, NULL, NULL);
    n += m > 0 ? m - 1 : 0;
    out[n++] = '\n';
    DWORD done;
    WriteFile(to_py, out, n, &done, NULL);
}

static DWORD WINAPI listen_py(void *unused) {
    size_t have = 0, room = 1 << 18;
    char *buf = malloc(room);
    DWORD got;
    while (buf && ReadFile(from_py, buf + have, (DWORD)(room - have), &got, NULL) && got) {
        have += got;
        char *a = buf, *z;
        while ((z = memchr(a, '\n', buf + have - a))) {
            *z = 0;
            int n = MultiByteToWideChar(CP_UTF8, 0, a, -1, NULL, 0);
            wchar_t *w = n > 0 ? malloc(n * sizeof *w) : NULL;
            if (w) {
                MultiByteToWideChar(CP_UTF8, 0, a, -1, w, n);
                if (!PostMessageW(win, WM_LINE, 0, (LPARAM)w)) free(w);
            }
            a = z + 1;
        }
        have -= a - buf;
        memmove(buf, a, have);
        if (have == room) have = 0;   /* nothing real is this long */
    }
    free(buf);
    PostMessageW(win, WM_GONE, 0, 0);
    return 0;
}

static void set_work(int now) {
    if (taskbar) {
        ITaskbarList3_SetProgressState(taskbar, win, now < 0 ? TBPF_NOPROGRESS : TBPF_NORMAL);
        if (now >= 0) ITaskbarList3_SetProgressValue(taskbar, win, now ? now : 1, 100);
    }
    BOOL same = (now < 0) == (work < 0);
    work = now;
    if (same) return;
    if (now >= 0) {   /* don't let the computer fall asleep, or shut down without asking, in the middle of a film */
        SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED);
        ShutdownBlockReasonCreate(win, L"Matinee is still working.");
    } else {
        SetThreadExecutionState(ES_CONTINUOUS);
        ShutdownBlockReasonDestroy(win);
        FLASHWINFO f = {sizeof f, win, FLASHW_TRAY | FLASHW_TIMERNOFG, 3, 0};
        if (GetForegroundWindow() != win) FlashWindowEx(&f);
    }
}

/* The system's own "Open" and "Save as" */
static void pick(BOOL save, wchar_t *where, wchar_t *kinds) {
    IFileDialog *d = NULL;
    IShellItem *it = NULL;
    wchar_t *got = NULL, *name = where, *slash = wcsrchr(where, L'\\'), old = 0;
    if (SUCCEEDED(CoCreateInstance(save ? &CLSID_FileSaveDialog : &CLSID_FileOpenDialog, NULL, CLSCTX_INPROC_SERVER, &IID_IFileDialog, (void **)&d))) {
        FILEOPENDIALOGOPTIONS o = 0;
        IFileDialog_GetOptions(d, &o);
        IFileDialog_SetOptions(d, (o & ~FOS_OVERWRITEPROMPT) | FOS_FORCEFILESYSTEM | FOS_PATHMUSTEXIST | (save ? 0 : FOS_FILEMUSTEXIST));
        if (save) {   /* nothing is ever replaced: a name that is taken gets a number */
            COMDLG_FILTERSPEC s[] = {{L"Matroska film", L"*.mkv"}, {L"MP4 film", L"*.mp4"}};
            if (slash) name = slash + 1;
            wchar_t *dot = wcsrchr(name, L'.');
            BOOL mp4 = dot && !_wcsicmp(dot, L".mp4");
            IFileDialog_SetFileTypes(d, 2, s);
            IFileDialog_SetFileTypeIndex(d, mp4 ? 2 : 1);
            IFileDialog_SetDefaultExtension(d, mp4 ? L"mp4" : L"mkv");
            IFileDialog_SetFileName(d, name);
            IFileDialog_SetTitle(d, L"Save the new film as");
            if (slash) old = slash[1], slash[1] = 0;   /* keeps the slash, so C:\ stays a folder */
        } else {
            COMDLG_FILTERSPEC s[] = {{L"Films", kinds}, {L"All files", L"*.*"}};
            IFileDialog_SetFileTypes(d, 2, s);
            IFileDialog_SetTitle(d, L"Choose a film");
        }
        if ((!save || slash) && *where && SUCCEEDED(SHCreateItemFromParsingName(where, NULL, &IID_IShellItem, (void **)&it))) {
            IFileDialog_SetFolder(d, it);
            IShellItem_Release(it);
        }
        if (old) slash[1] = old;
        it = NULL;
        if (SUCCEEDED(IFileDialog_Show(d, win)) && SUCCEEDED(IFileDialog_GetResult(d, &it))) {
            IShellItem_GetDisplayName(it, SIGDN_FILESYSPATH, &got);
            IShellItem_Release(it);
        }
        IFileDialog_Release(d);
    }
    say(L"picked", got ? got : L"");
    CoTaskMemFree(got);
}

static void go(void) {
    if (web && page) ICoreWebView2_Navigate(web, page);
}

static void give_film(void) {
    if (!ready || !film || !web) return;
    ICoreWebView2_PostWebMessageAsString(web, film);
    free(film);
    film = NULL;
}

static void heard(wchar_t *line) {
    wchar_t none[1] = L"", *a = wcschr(line, L'\t'), *b = NULL;
    if (a) { *a++ = 0; if ((b = wcschr(a, L'\t'))) *b++ = 0; }
    if (!a) a = none;
    if (!b) b = none;
    if (!wcscmp(line, L"url")) {
        const wchar_t *end = wcsstr(a, L"://");
        end = end ? wcschr(end + 3, L'/') : NULL;
        if (!end || end - a > 120) return;
        wcsncpy(origin, a, end - a + 1);
        waiting = FALSE;
        InvalidateRect(win, NULL, TRUE);
        free(page);
        page = copy(a);
        go();
    } else if (!wcscmp(line, L"wait")) {   /* the last window's work is still stopping, and two may not share one library */
        waiting = TRUE;
        InvalidateRect(win, NULL, TRUE);
    } else if (!wcscmp(line, L"work")) set_work(_wtoi(a));
    else if (!wcscmp(line, L"quit")) PostMessageW(win, WM_CLOSE, 0, 0);   /* a newer version is waiting */
    else if (!wcscmp(line, L"open")) pick(FALSE, a, b);
    else if (!wcscmp(line, L"save")) pick(TRUE, a, b);
}

/* --- WebView2: every event handler has the same shape, so one kind of object serves them all --- */

typedef struct Handler Handler;
typedef HRESULT (*Action)(void *a, void *b);
typedef struct {
    HRESULT (STDMETHODCALLTYPE *query)(Handler *, REFIID, void **);
    ULONG (STDMETHODCALLTYPE *add)(Handler *), (STDMETHODCALLTYPE *drop)(Handler *);
    HRESULT (STDMETHODCALLTYPE *invoke)(Handler *, void *, void *);
} Table;
struct Handler { const Table *table; const IID *iid; Action act; };

static HRESULT STDMETHODCALLTYPE h_query(Handler *h, REFIID iid, void **out) {
    BOOL yes = IsEqualIID(iid, &IID_IUnknown) || IsEqualIID(iid, h->iid);
    *out = yes ? h : NULL;
    return yes ? S_OK : E_NOINTERFACE;
}
static ULONG STDMETHODCALLTYPE h_one(Handler *h) { return 1; }   /* they live as long as the program */
static HRESULT STDMETHODCALLTYPE h_invoke(Handler *h, void *a, void *b) { return h->act(a, b); }
static const Table table = {h_query, h_one, h_one, h_invoke};
#define HANDLER(name, type, act) static Handler name = {&table, &IID_ICoreWebView2##type##EventHandler, act}

static BOOL ours(const wchar_t *uri) { return *origin && !wcsncmp(uri, origin, wcslen(origin)); }

/* Links to other sites open in the person's own browser */
static void outside(const wchar_t *uri) {
    if (!_wcsnicmp(uri, L"https://", 8) || (!_wcsnicmp(uri, L"http://", 7) && !ours(uri))) ShellExecuteW(win, L"open", uri, NULL, NULL, SW_SHOWNORMAL);
}

static HRESULT on_navigate(void *a, void *b) {
    ICoreWebView2NavigationStartingEventArgs *e = b;
    wchar_t *uri = NULL;
    if (FAILED(ICoreWebView2NavigationStartingEventArgs_get_Uri(e, &uri)) || !uri || !ours(uri)) {
        ICoreWebView2NavigationStartingEventArgs_put_Cancel(e, TRUE);
        if (uri) outside(uri);
    } else ready = FALSE;
    CoTaskMemFree(uri);
    return S_OK;
}

static HRESULT on_new_window(void *a, void *b) {
    ICoreWebView2NewWindowRequestedEventArgs *e = b;
    wchar_t *uri = NULL;
    ICoreWebView2NewWindowRequestedEventArgs_put_Handled(e, TRUE);
    if (SUCCEEDED(ICoreWebView2NewWindowRequestedEventArgs_get_Uri(e, &uri)) && uri) outside(uri);
    CoTaskMemFree(uri);
    return S_OK;
}

static HRESULT on_loaded(void *a, void *b) {
    if (!shown && box) {
        shown = TRUE;
        ICoreWebView2Controller_put_IsVisible(box, !IsIconic(win));
        if (GetForegroundWindow() == win) ICoreWebView2Controller_MoveFocus(box, COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC);
        InvalidateRect(win, NULL, TRUE);
    }
    return S_OK;
}

/* Right click: only what helps with text. "Back", "Reload", "Inspect" and the like are a browser's. */
static HRESULT on_menu(void *a, void *b) {
    static const wchar_t *keep[] = {L"undo", L"redo", L"cut", L"copy", L"paste", L"selectAll"};
    ICoreWebView2ContextMenuRequestedEventArgs *e = b;
    ICoreWebView2ContextMenuItemCollection *items = NULL;
    UINT32 n = 0, left = 0;
    if (SUCCEEDED(ICoreWebView2ContextMenuRequestedEventArgs_get_MenuItems(e, &items))) {
        ICoreWebView2ContextMenuItemCollection_get_Count(items, &n);
        while (n--) {
            ICoreWebView2ContextMenuItem *i = NULL;
            wchar_t *name = NULL;
            BOOL ok = FALSE, on = FALSE;
            if (FAILED(ICoreWebView2ContextMenuItemCollection_GetValueAtIndex(items, n, &i))) continue;
            ICoreWebView2ContextMenuItem_get_Name(i, &name);
            ICoreWebView2ContextMenuItem_get_IsEnabled(i, &on);
            for (int k = 0; name && k < (int)ARRAYSIZE(keep); k++) ok |= !wcscmp(name, keep[k]);
            if (ok) left += on; else ICoreWebView2ContextMenuItemCollection_RemoveValueAtIndex(items, n);
            CoTaskMemFree(name);
            ICoreWebView2ContextMenuItem_Release(i);
        }
        ICoreWebView2ContextMenuItemCollection_Release(items);
    }
    if (!left) ICoreWebView2ContextMenuRequestedEventArgs_put_Handled(e, TRUE);
    return S_OK;
}

/* The path of the file the page was given, or NULL */
static wchar_t *dropped(ICoreWebView2WebMessageReceivedEventArgs *e) {
    ICoreWebView2WebMessageReceivedEventArgs2 *e2 = NULL;
    ICoreWebView2ObjectCollectionView *all = NULL;
    IUnknown *first = NULL;
    ICoreWebView2File *f = NULL;
    wchar_t *path = NULL;
    UINT32 n = 0;
    if (FAILED(ICoreWebView2WebMessageReceivedEventArgs_QueryInterface(e, &IID_ICoreWebView2WebMessageReceivedEventArgs2, (void **)&e2))) return NULL;
    if (SUCCEEDED(ICoreWebView2WebMessageReceivedEventArgs2_get_AdditionalObjects(e2, &all)) && all) {
        ICoreWebView2ObjectCollectionView_get_Count(all, &n);
        if (n && SUCCEEDED(ICoreWebView2ObjectCollectionView_GetValueAtIndex(all, 0, &first)) && first) {
            if (SUCCEEDED(IUnknown_QueryInterface(first, &IID_ICoreWebView2File, (void **)&f))) {
                ICoreWebView2File_get_Path(f, &path);
                ICoreWebView2File_Release(f);
            }
            IUnknown_Release(first);
        }
        ICoreWebView2ObjectCollectionView_Release(all);
    }
    ICoreWebView2WebMessageReceivedEventArgs2_Release(e2);
    return path;
}

/* The page says "ready" once it can take a film, and "drop" with the file that was dropped on it */
static HRESULT on_message(void *a, void *b) {
    ICoreWebView2WebMessageReceivedEventArgs *e = b;
    wchar_t *from = NULL, *text = NULL;
    ICoreWebView2WebMessageReceivedEventArgs_get_Source(e, &from);
    if (from && ours(from) && SUCCEEDED(ICoreWebView2WebMessageReceivedEventArgs_TryGetWebMessageAsString(e, &text)) && text) {
        if (!wcscmp(text, L"ready")) ready = TRUE;
        if (!wcscmp(text, L"drop")) {
            wchar_t *path = dropped(e);
            if (path && *path) free(film), film = copy(path);
            CoTaskMemFree(path);
        }
        give_film();
    }
    CoTaskMemFree(from);
    CoTaskMemFree(text);
    return S_OK;
}

static HRESULT on_permission(void *a, void *b) {   /* camera, place, notifications: Matinee needs none of them */
    ICoreWebView2PermissionRequestedEventArgs_put_State((ICoreWebView2PermissionRequestedEventArgs *)b, COREWEBVIEW2_PERMISSION_STATE_DENY);
    return S_OK;
}

static HRESULT on_full(void *a, void *b) {   /* the film's own full screen button */
    BOOL on = FALSE;
    ICoreWebView2_get_ContainsFullScreenElement(web, &on);
    if (on == full) return S_OK;
    if (on) {
        MONITORINFO m = {sizeof m};
        normal_style = GetWindowLongW(win, GWL_STYLE);
        GetWindowPlacement(win, &normal_place);
        GetMonitorInfoW(MonitorFromWindow(win, MONITOR_DEFAULTTONEAREST), &m);
        full = TRUE;
        SetWindowLongW(win, GWL_STYLE, normal_style & ~(WS_OVERLAPPEDWINDOW | WS_MAXIMIZE));
        SetWindowPos(win, HWND_TOP, m.rcMonitor.left, m.rcMonitor.top, m.rcMonitor.right - m.rcMonitor.left, m.rcMonitor.bottom - m.rcMonitor.top, SWP_NOOWNERZORDER | SWP_FRAMECHANGED);
    } else {
        full = FALSE;
        SetWindowLongW(win, GWL_STYLE, normal_style & ~WS_MAXIMIZE);
        SetWindowPlacement(win, &normal_place);
        SetWindowPos(win, NULL, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOOWNERZORDER | SWP_FRAMECHANGED);
    }
    return S_OK;
}

static void drop_web(void) {
    if (web) ICoreWebView2_Release(web), web = NULL;
    if (box) ICoreWebView2Controller_Close(box), ICoreWebView2Controller_Release(box), box = NULL;
    shown = ready = FALSE;
}

/* The part that draws the page crashed. The work goes on in Python, so only the page has to come back. */
static HRESULT on_failed(void *a, void *b) {
    COREWEBVIEW2_PROCESS_FAILED_KIND kind;
    if (FAILED(ICoreWebView2ProcessFailedEventArgs_get_ProcessFailedKind((ICoreWebView2ProcessFailedEventArgs *)b, &kind))) return S_OK;
    BOOL gone = kind == COREWEBVIEW2_PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED;
    if ((gone || kind == COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED) && ++retries > 5) SetTimer(win, 2, 1, NULL);
    else if (kind == COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED) go();
    else if (gone) SetTimer(win, 1, 500, NULL);
    return S_OK;
}

HANDLER(navigate, NavigationStarting, on_navigate);
HANDLER(new_window, NewWindowRequested, on_new_window);
HANDLER(loaded, NavigationCompleted, on_loaded);
HANDLER(menu, ContextMenuRequested, on_menu);
HANDLER(message, WebMessageReceived, on_message);
HANDLER(permission, PermissionRequested, on_permission);
HANDLER(fullscreen, ContainsFullScreenElementChanged, on_full);
HANDLER(failed, ProcessFailed, on_failed);

static void colours(void) {
    DWORD light = 1, n = sizeof light;
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize", L"AppsUseLightTheme", RRF_RT_REG_DWORD, NULL, &light, &n);
    dark = !light;
    if (back) DeleteObject(back);
    back = CreateSolidBrush(dark ? RGB(0x13, 0x1a, 0x22) : RGB(0xec, 0xef, 0xf2));   /* the page's own background */
    if (FAILED(DwmSetWindowAttribute(win, 20, &dark, sizeof dark))) DwmSetWindowAttribute(win, 19, &dark, sizeof dark);
    ICoreWebView2Controller2 *c = NULL;
    if (box && SUCCEEDED(ICoreWebView2Controller_QueryInterface(box, &IID_ICoreWebView2Controller2, (void **)&c))) {
        COREWEBVIEW2_COLOR k = {255, dark ? 0x13 : 0xec, dark ? 0x1a : 0xef, dark ? 0x22 : 0xf2};
        ICoreWebView2Controller2_put_DefaultBackgroundColor(c, k);
        ICoreWebView2Controller2_Release(c);
    }
    InvalidateRect(win, NULL, TRUE);
}

static void fit(void) {
    RECT r;
    GetClientRect(win, &r);
    if (box) ICoreWebView2Controller_put_Bounds(box, r);
}

/* Settings that an older WebView2 may not know are asked for one by one */
#define WITH(n, call) do { ICoreWebView2Settings##n *x = NULL; if (SUCCEEDED(ICoreWebView2Settings_QueryInterface(s, &IID_ICoreWebView2Settings##n, (void **)&x))) { call; ICoreWebView2Settings##n##_Release(x); } } while (0)

static HRESULT on_box(void *a, void *b) {
    if (leaving) return S_OK;
    if (FAILED((HRESULT)(LONG_PTR)a) || !b) { without_webview(); return S_OK; }
    EventRegistrationToken t;
    ICoreWebView2Settings *s = NULL;
    ICoreWebView2_11 *w11 = NULL;
    box = b;
    ICoreWebView2Controller_AddRef(box);
    ICoreWebView2Controller_get_CoreWebView2(box, &web);
    if (!web) { without_webview(); return S_OK; }
    if (SUCCEEDED(ICoreWebView2_get_Settings(web, &s))) {
        ICoreWebView2Settings_put_AreDevToolsEnabled(s, FALSE);
        ICoreWebView2Settings_put_IsStatusBarEnabled(s, FALSE);
        ICoreWebView2Settings_put_AreHostObjectsAllowed(s, FALSE);
        ICoreWebView2Settings_put_IsBuiltInErrorPageEnabled(s, FALSE);
        WITH(3, ICoreWebView2Settings3_put_AreBrowserAcceleratorKeysEnabled(x, FALSE));
        WITH(4, ICoreWebView2Settings4_put_IsPasswordAutosaveEnabled(x, FALSE); ICoreWebView2Settings4_put_IsGeneralAutofillEnabled(x, FALSE));
        WITH(6, ICoreWebView2Settings6_put_IsSwipeNavigationEnabled(x, FALSE));
        WITH(8, ICoreWebView2Settings8_put_IsReputationCheckingRequired(x, FALSE));   /* nothing is sent anywhere to be checked */
    }
    ICoreWebView2_add_NavigationStarting(web, (void *)&navigate, &t);
    ICoreWebView2_add_NewWindowRequested(web, (void *)&new_window, &t);
    ICoreWebView2_add_NavigationCompleted(web, (void *)&loaded, &t);
    ICoreWebView2_add_WebMessageReceived(web, (void *)&message, &t);
    ICoreWebView2_add_PermissionRequested(web, (void *)&permission, &t);
    ICoreWebView2_add_ContainsFullScreenElementChanged(web, (void *)&fullscreen, &t);
    ICoreWebView2_add_ProcessFailed(web, (void *)&failed, &t);
    if (SUCCEEDED(ICoreWebView2_QueryInterface(web, &IID_ICoreWebView2_11, (void **)&w11))) {
        ICoreWebView2_11_add_ContextMenuRequested(w11, (void *)&menu, &t);
        ICoreWebView2_11_Release(w11);
    } else if (s) ICoreWebView2Settings_put_AreDefaultContextMenusEnabled(s, FALSE);
    if (s) ICoreWebView2Settings_Release(s);
    ICoreWebView2Controller_put_IsVisible(box, FALSE);
    colours();
    fit();
    go();
    return S_OK;
}
static Handler made_box = {&table, &IID_ICoreWebView2CreateCoreWebView2ControllerCompletedHandler, on_box};

static HRESULT on_environment(void *a, void *b) {
    if (leaving) return S_OK;
    if (FAILED((HRESULT)(LONG_PTR)a) || !b || FAILED(ICoreWebView2Environment_CreateCoreWebView2Controller((ICoreWebView2Environment *)b, win, (void *)&made_box))) without_webview();
    return S_OK;
}
static Handler made_environment = {&table, &IID_ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler, on_environment};

typedef HRESULT (STDAPICALLTYPE *Create)(PCWSTR, PCWSTR, ICoreWebView2EnvironmentOptions *, void *);
typedef HRESULT (STDAPICALLTYPE *Version)(PCWSTR, LPWSTR *);
static Create create;

static BOOL have_webview(void) {
    static wchar_t p[33000];
    wchar_t *v = NULL;
    _snwprintf(p, 32999, L"%ls\\WebView2Loader.dll", dir);
    HMODULE m = LoadLibraryW(p);
    Version version = m ? (Version)(void *)GetProcAddress(m, "GetAvailableCoreWebView2BrowserVersionString") : NULL;
    create = m ? (Create)(void *)GetProcAddress(m, "CreateCoreWebView2EnvironmentWithOptions") : NULL;
    BOOL ok = version && create && SUCCEEDED(version(NULL, &v)) && v && *v;
    CoTaskMemFree(v);
    return ok;
}

static void start_web(void) {
    static wchar_t p[33000];
    _snwprintf(p, 32999, L"%ls\\webview", data);
    if (FAILED(create(NULL, p, NULL, &made_environment))) without_webview();
}

/* --- the window --- */

static FILE *place_file(const wchar_t *how) {
    static wchar_t p[33000];
    _snwprintf(p, 32999, L"%ls\\window.place", data);
    return _wfopen(p, how);
}

static void remember(void) {
    WINDOWPLACEMENT w = {sizeof w};
    if (full) w = normal_place; else if (!GetWindowPlacement(win, &w)) return;
    if (w.showCmd == SW_SHOWMINIMIZED) w.showCmd = w.flags & WPF_RESTORETOMAXIMIZED ? SW_SHOWMAXIMIZED : SW_SHOWNORMAL;
    FILE *f = place_file(L"wb");
    if (f) fwrite(&w, sizeof w, 1, f), fclose(f);
}

static void first_place(int show) {
    WINDOWPLACEMENT w = {0};
    FILE *f = place_file(L"rb");
    BOOL ok = f && fread(&w, sizeof w, 1, f) == 1 && w.length == sizeof w;
    if (f) fclose(f);
    RECT r = w.rcNormalPosition;
    if (ok && r.right - r.left >= 300 && r.bottom - r.top >= 200 && MonitorFromRect(&r, MONITOR_DEFAULTTONULL)) {
        w.showCmd = w.showCmd == SW_SHOWMAXIMIZED ? SW_SHOWMAXIMIZED : SW_SHOWNORMAL;
        SetWindowPlacement(win, &w);
        return;
    }
    MONITORINFO m = {sizeof m};
    GetMonitorInfoW(MonitorFromWindow(win, MONITOR_DEFAULTTOPRIMARY), &m);
    int dpi = GetDpiForWindow(win), sw = m.rcWork.right - m.rcWork.left, sh = m.rcWork.bottom - m.rcWork.top;
    int cx = min(MulDiv(START_W, dpi, 96), sw), cy = min(MulDiv(START_H, dpi, 96), sh);
    SetWindowPos(win, NULL, m.rcWork.left + (sw - cx) / 2, m.rcWork.top + (sh - cy) / 2, cx, cy, SWP_NOZORDER);
    ShowWindow(win, show == SW_SHOWMINIMIZED || show == SW_SHOWMINNOACTIVE || show == SW_SHOWMAXIMIZED ? show : SW_SHOWNORMAL);
}

/* The work ended while the question was open: it answers itself, and the window stays */
static HRESULT CALLBACK asking(HWND h, UINT what, WPARAM w, LPARAM l, LONG_PTR x) {
    if (what == TDN_TIMER && work < 0) SendMessageW(h, TDM_CLICK_BUTTON, IDNO, 0);
    return S_OK;
}

static BOOL may_quit(void) {
    if (work < 0) return TRUE;
    TASKDIALOG_BUTTON b[] = {{IDNO, L"Keep working"}, {IDYES, L"Quit"}};
    TASKDIALOGCONFIG c = {sizeof c};
    int hit = IDNO;
    c.hwndParent = win;
    c.dwFlags = TDF_POSITION_RELATIVE_TO_WINDOW | TDF_ALLOW_DIALOG_CANCELLATION | TDF_CALLBACK_TIMER;
    c.pfCallback = asking;
    c.pszWindowTitle = NAME;
    c.pszMainIcon = TD_WARNING_ICON;
    c.pszMainInstruction = L"Matinee is still working.";
    c.pszContent = L"If you quit now, this step stops. Going through a film carries on from there next time; anything else starts again. Your choices are kept.";
    c.cButtons = 2;
    c.pButtons = b;
    c.nDefaultButton = IDNO;
    if (FAILED(TaskDialogIndirect(&c, &hit, NULL, NULL)))
        hit = MessageBoxW(win, L"Matinee is still working. If you quit now, this step stops. Going through a film carries on from there next time; anything else starts again. Your choices are kept.\n\nQuit anyway?", NAME, MB_ICONWARNING | MB_YESNO | MB_DEFBUTTON2);
    return hit == IDYES;
}

static LRESULT CALLBACK proc(HWND h, UINT m, WPARAM w, LPARAM l) {
    if (m == taskbar_made && m) { set_work(work); return 0; }
    switch (m) {
    case WM_LINE:
        heard((wchar_t *)l);
        free((wchar_t *)l);
        return 0;
    case WM_GONE:
        if (leaving) return 0;
        leaving = TRUE;
        set_work(-1);
        {
            static wchar_t t[33000];
            _snwprintf(t, 32999, L"Matinee stopped unexpectedly. Open it again; your films and choices are kept.\n\nDetails are in %ls\\matinee.log", data);
            tell(t);
        }
        remember();
        DestroyWindow(h);
        return 0;
    case WM_TIMER:   /* the web view's own program ended: make a new one, unless that keeps happening */
        KillTimer(h, w);
        if (w == 2 && !leaving) {
            tell(L"The part of Windows that shows Matinee's window (Microsoft WebView2) keeps stopping. Restart the computer and open Matinee again. If that doesn't help, repair \"Microsoft Edge WebView2 Runtime\" under Settings, Apps. Your films and choices are kept.");
            SendMessageW(h, WM_CLOSE, 0, 0);
        }
        if (w == 1 && !leaving) { drop_web(); start_web(); }
        return 0;
    case WM_COPYDATA: {   /* a second copy was started with a film */
        COPYDATASTRUCT *c = (COPYDATASTRUCT *)l;
        const wchar_t *s = c->lpData;
        size_t n = c->cbData / sizeof *s;
        if (c->dwData != 1 || n < 2 || n > 32767 || s[n - 1]) return FALSE;
        free(film);
        film = copy(s);
        give_film();
        return TRUE;
    }
    case WM_SIZE:
        if (box && w != SIZE_MINIMIZED) fit();
        if (box && shown) ICoreWebView2Controller_put_IsVisible(box, w != SIZE_MINIMIZED);
        return 0;
    case WM_MOVE:
        if (box) ICoreWebView2Controller_NotifyParentWindowPositionChanged(box);
        return 0;
    case WM_SETFOCUS:
        if (box && shown) ICoreWebView2Controller_MoveFocus(box, COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC);
        return 0;
    case WM_GETMINMAXINFO: {
        int dpi = GetDpiForWindow(h);
        ((MINMAXINFO *)l)->ptMinTrackSize = (POINT){MulDiv(MIN_W, dpi ? dpi : 96, 96), MulDiv(MIN_H, dpi ? dpi : 96, 96)};
        return 0;
    }
    case WM_DPICHANGED: {
        RECT *r = (RECT *)l;
        SetWindowPos(h, NULL, r->left, r->top, r->right - r->left, r->bottom - r->top, SWP_NOZORDER | SWP_NOACTIVATE);
        return 0;
    }
    case WM_SETTINGCHANGE:
        if (l && !wcscmp((wchar_t *)l, L"ImmersiveColorSet")) colours();
        return 0;
    case WM_ERASEBKGND: {
        RECT r;
        GetClientRect(h, &r);
        FillRect((HDC)w, &r, back ? back : (HBRUSH)(COLOR_WINDOW + 1));
        return 1;
    }
    case WM_PAINT: {
        PAINTSTRUCT p;
        HDC dc = BeginPaint(h, &p);
        if (!shown) {
            RECT r;
            GetClientRect(h, &r);
            HFONT f = CreateFontW(-MulDiv(15, GetDpiForWindow(h), 96), 0, 0, 0, FW_NORMAL, 0, 0, 0, DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, 0, L"Segoe UI"), old = SelectObject(dc, f);
            SetBkMode(dc, TRANSPARENT);
            SetTextColor(dc, dark ? RGB(0x9a, 0xa8, 0xb6) : RGB(0x5a, 0x68, 0x78));
            DrawTextW(dc, waiting ? L"Finishing what Matinee was doing before\x2026" : L"Opening Matinee\x2026", -1, &r, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
            DeleteObject(SelectObject(dc, old));
        }
        EndPaint(h, &p);
        return 0;
    }
    case WM_QUERYENDSESSION:
        return work < 0;   /* Windows then shows why, and the person can still choose to shut down */
    case WM_ENDSESSION:
        if (w) remember();
        return 0;
    case WM_CLOSE:
        if (!may_quit()) return 0;
        leaving = TRUE;
        remember();
        DestroyWindow(h);
        return 0;
    case WM_DESTROY:
        drop_web();
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(h, m, w, l);
}

/* Matinee is already open: bring it forward, and hand over a film if there is one */
static BOOL already_open(void) {
    CreateMutexW(NULL, FALSE, L"Local\\app.matinee.window");
    if (GetLastError() != ERROR_ALREADY_EXISTS) return FALSE;
    for (int i = 0; i < 50; i++, Sleep(100)) {
        HWND other = FindWindowW(CLASS, NULL);
        if (!other) continue;
        if (IsIconic(other)) ShowWindow(other, SW_RESTORE);
        SetForegroundWindow(GetLastActivePopup(other));
        if (film) {
            COPYDATASTRUCT c = {1, (DWORD)((wcslen(film) + 1) * sizeof *film), film};
            SendMessageTimeoutW(other, WM_COPYDATA, 0, (LPARAM)&c, SMTO_ABORTIFHUNG, 3000, NULL);
        }
        return TRUE;
    }
    return FALSE;
}

/* Help for whoever starts this from a terminal: into a pipe or the terminal if there is one, else in a box. */
static int help(void) {
    static const char say[] = "Matinee " VERSION_TEXT "\r\n"
        "  Matinee.exe [FILM]     open the window, with this film if one is named\r\n"
        "  Matinee.exe --version\r\n"
        "Without a window, from the folder Matinee is in:\r\n"
        "  python\\python.exe -m matinee cli --help\r\n";
    BOOL all = !wcsstr(GetCommandLineW(), L"--version");
    DWORD n = (DWORD)(all ? sizeof say - 1 : strchr(say, '\n') + 1 - say);
    HANDLE out = GetStdHandle(STD_OUTPUT_HANDLE);
    if (!out || out == INVALID_HANDLE_VALUE || GetFileType(out) == FILE_TYPE_UNKNOWN)
        out = AttachConsole(ATTACH_PARENT_PROCESS) ? CreateFileW(L"CONOUT$", GENERIC_WRITE | GENERIC_READ, FILE_SHARE_WRITE, NULL, OPEN_EXISTING, 0, NULL) : INVALID_HANDLE_VALUE;
    if (out != INVALID_HANDLE_VALUE && WriteFile(out, say, n, &n, NULL)) return 0;
    wchar_t w[sizeof say];
    MultiByteToWideChar(CP_UTF8, 0, say, -1, w, sizeof say);
    if (!all) *wcschr(w, L'\r') = 0;
    MessageBoxW(NULL, w, NAME, MB_OK);
    return 0;
}

int WINAPI wWinMain(HINSTANCE me, HINSTANCE none, PWSTR args, int show) {
    SetEnvironmentVariableW(L"ORT_DISABLE_TELEMETRY", L"1");
    DWORD n = GetModuleFileNameW(NULL, dir, 32000);
    if (!n || n >= 32000) return 1;
    *wcsrchr(dir, L'\\') = 0;
    n = GetEnvironmentVariableW(L"MATINEE_HOME", data, 32000);
    if (!n || n >= 32000) {
        n = GetEnvironmentVariableW(L"LOCALAPPDATA", data, 32000);
        if (!n || n >= 32000) { missing(); return 1; }
        wcscat(data, L"\\Matinee");
    }
    CreateDirectoryW(data, NULL);
    if (*args) {   /* a film dropped on the icon, or "Open with" */
        int c;
        wchar_t **v = CommandLineToArgvW(GetCommandLineW(), &c);
        if (v && c > 1 && (!wcscmp(v[1], L"--help") || !wcscmp(v[1], L"-h") || !wcscmp(v[1], L"--version"))) return help();
        if (v && c > 1) {
            static wchar_t p[32768];
            n = GetFullPathNameW(v[1], 32768, p, NULL);
            if (n && n < 32768 && GetFileAttributesW(p) != INVALID_FILE_ATTRIBUTES) film = copy(p);
        }
        LocalFree(v);
    }
    OleInitialize(NULL);
    if (already_open()) return 0;
    if (!have_webview()) { without_webview(); return 0; }

    SetEnvironmentVariableW(L"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", L"--autoplay-policy=no-user-gesture-required --disable-background-networking");
    WNDCLASSEXW k = {sizeof k, 0, proc, 0, 0, me, LoadIconW(me, MAKEINTRESOURCEW(1)), LoadCursorW(NULL, IDC_ARROW), NULL, NULL, CLASS, NULL};
    k.hIconSm = LoadImageW(me, MAKEINTRESOURCEW(1), IMAGE_ICON, GetSystemMetrics(SM_CXSMICON), GetSystemMetrics(SM_CYSMICON), 0);
    RegisterClassExW(&k);
    taskbar_made = RegisterWindowMessageW(L"TaskbarButtonCreated");
    if (SUCCEEDED(CoCreateInstance(&CLSID_TaskbarList, NULL, CLSCTX_INPROC_SERVER, &IID_ITaskbarList3, (void **)&taskbar))) ITaskbarList3_HrInit(taskbar);
    if (!start_python(TRUE)) { missing(); return 1; }
    win = CreateWindowExW(0, CLASS, NAME, WS_OVERLAPPEDWINDOW | WS_CLIPCHILDREN, CW_USEDEFAULT, CW_USEDEFAULT, START_W, START_H, NULL, NULL, me, NULL);
    if (!win) return 1;
    colours();
    first_place(show);
    CloseHandle(CreateThread(NULL, 0, listen_py, NULL, 0, NULL));
    start_web();
    MSG m;
    while (GetMessageW(&m, NULL, 0, 0) > 0) {
        TranslateMessage(&m);
        DispatchMessageW(&m);
    }
    return 0;   /* the pipe closes with this program, which tells Python to finish up and go */
}
