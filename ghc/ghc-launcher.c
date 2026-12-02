/* Runs ../lib/<GHC_DIR>/bin/<this executable's name> with the same arguments.

   GHC on Windows looks for its library directory at <exe>/../lib, so its
   executables live in lib/<GHC_DIR>/bin.  This launcher is installed under
   each tool's name in bin/, where cmd, PowerShell and cabal find it.  */

#include <windows.h>

#ifndef GHC_DIR
#error "define GHC_DIR, e.g. -DGHC_DIR=L\"ghc-9.14.2\""
#endif

static void *alloc(size_t n)
{
    void *p = HeapAlloc(GetProcessHeap(), 0, n);
    if (!p)
        ExitProcess(127);
    return p;
}

static void fail(const wchar_t *what, const wchar_t *path)
{
    DWORD err = GetLastError(), n;
    wchar_t code[32];
    wsprintfW(code, L" (error %lu)\r\n", err);
    const wchar_t *parts[] = { L"ghc launcher: ", what, L" ", path ? path : L"", code };
    HANDLE h = GetStdHandle(STD_ERROR_HANDLE);
    for (int i = 0; i < 5; i++) {
        int bytes = WideCharToMultiByte(CP_UTF8, 0, parts[i], -1, NULL, 0, NULL, NULL);
        char *s = alloc(bytes);
        WideCharToMultiByte(CP_UTF8, 0, parts[i], -1, s, bytes, NULL, NULL);
        WriteFile(h, s, bytes - 1, &n, NULL);
    }
    ExitProcess(127);
}

/* The rest of the command line after argv[0], as CommandLineToArgvW splits it. */
static const wchar_t *after_argv0(const wchar_t *cmd)
{
    if (*cmd == L'"') {
        for (cmd++; *cmd && *cmd != L'"'; cmd++)
            ;
        if (*cmd)
            cmd++;
    } else {
        while (*cmd && *cmd != L' ' && *cmd != L'\t')
            cmd++;
    }
    return cmd;
}

int wmain(void)
{
    /* This executable's path, however long. */
    DWORD size = MAX_PATH, len;
    wchar_t *self;
    for (;;) {
        self = alloc(size * sizeof(wchar_t));
        len = GetModuleFileNameW(NULL, self, size);
        if (len == 0)
            fail(L"cannot find its own path", NULL);
        if (len < size)
            break;
        HeapFree(GetProcessHeap(), 0, self);
        size *= 2;
    }

    wchar_t *name = self + len;
    while (name > self && name[-1] != L'\\' && name[-1] != L'/')
        name--;
    if (name == self)
        fail(L"has no directory in", self);
    name[-1] = L'\0';                       /* self is now bin's directory */

    /* <bin>\..\lib\<GHC_DIR>\bin\<name>, with .. resolved. */
    const wchar_t *mid = L"\\..\\lib\\" GHC_DIR L"\\bin\\";
    wchar_t *raw = alloc((lstrlenW(self) + lstrlenW(mid) + lstrlenW(name) + 1) * sizeof(wchar_t));
    lstrcpyW(raw, self);
    lstrcatW(raw, mid);
    lstrcatW(raw, name);
    DWORD tlen = GetFullPathNameW(raw, 0, NULL, NULL);
    if (tlen == 0)
        fail(L"cannot resolve", raw);
    wchar_t *target = alloc(tlen * sizeof(wchar_t));
    if (!GetFullPathNameW(raw, tlen, target, NULL))
        fail(L"cannot resolve", raw);

    /* "<target>" followed by the original arguments, untouched. */
    const wchar_t *rest = after_argv0(GetCommandLineW());
    wchar_t *cmdline = alloc((lstrlenW(target) + lstrlenW(rest) + 3) * sizeof(wchar_t));
    lstrcpyW(cmdline, L"\"");
    lstrcatW(cmdline, target);
    lstrcatW(cmdline, L"\"");
    lstrcatW(cmdline, rest);

    /* The child handles Ctrl-C; the launcher only waits for it.  If the
       launcher is killed, the job takes the child with it, but not the
       child's own children.  */
    SetConsoleCtrlHandler(NULL, TRUE);
    HANDLE job = CreateJobObjectW(NULL, NULL);
    if (job) {
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION info = { 0 };
        info.BasicLimitInformation.LimitFlags =
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK;
        SetInformationJobObject(job, JobObjectExtendedLimitInformation, &info, sizeof info);
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    GetStartupInfoW(&si);
    if (!CreateProcessW(target, cmdline, NULL, NULL, TRUE, CREATE_SUSPENDED,
                        NULL, NULL, &si, &pi))
        fail(L"cannot start", target);
    if (job)
        AssignProcessToJobObject(job, pi.hProcess);
    ResumeThread(pi.hThread);
    CloseHandle(pi.hThread);

    DWORD code = 1;
    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, &code);
    return (int)code;
}
