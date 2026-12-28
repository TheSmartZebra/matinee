// Matinee.exe: starts the bundled Python without a console window, from wherever Matinee is installed.
#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE a, HINSTANCE b, PWSTR args, int show) {
    static wchar_t dir[32768], cmd[33000];
    DWORD n = GetModuleFileNameW(NULL, dir, 32000);
    if (!n || n >= 32000) return 1;
    *wcsrchr(dir, L'\\') = 0;
    swprintf(cmd, 33000, L"\"%ls\\python\\pythonw.exe\" -X utf8 -m matinee", dir);
    STARTUPINFOW si = {sizeof si};
    PROCESS_INFORMATION pi;
    if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi)) {
        MessageBoxW(NULL, L"Matinee couldn't start because some of its files are missing.\nPlease install it again.", L"Matinee", MB_ICONERROR);
        return 1;
    }
    WaitForInputIdle(pi.hProcess, 3000);
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
