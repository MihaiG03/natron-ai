/*
 * Natron AI V2 launcher.
 *
 * A thin, transparent process that sets the environment the engine needs and
 * starts the right Natron binary. It is deliberately a normal, uncompressed
 * PE with full version resources and an asInvoker manifest: no packing, no
 * self-extraction, no privilege escalation, nothing that makes endpoint
 * protection suspicious.
 *
 *   NatronAIV2.exe                       -> Natron GUI with the watcher panel
 *   NatronAIV2.exe --watcher [--queue D] -> headless watcher in NatronRenderer
 *   NatronAIV2.exe --watcher --gui       -> GUI, watcher armed on startup
 *
 * Any other arguments are forwarded to Natron unchanged.
 *
 * Build (MinGW):
 *   windres natronaiv2.rc -O coff -o natronaiv2.res
 *   gcc -O2 -municode -mwindows launcher.c natronaiv2.res -o NatronAIV2.exe
 * Build (MSVC):
 *   rc natronaiv2.rc
 *   cl /O2 /DUNICODE /D_UNICODE launcher.c natronaiv2.res /link /SUBSYSTEM:WINDOWS
 */

#include <windows.h>
#include <shlwapi.h>
#include <stdio.h>

#define MAX_CMD 32768

static void directory_of_self(wchar_t *out, DWORD count)
{
    GetModuleFileNameW(NULL, out, count);
    PathRemoveFileSpecW(out);
}

/* Append "name=value" to the environment of this process. */
static void set_env(const wchar_t *name, const wchar_t *value)
{
    SetEnvironmentVariableW(name, value);
}

/* Prepend a directory to PATH so Natron finds its own DLLs first. */
static void prepend_path(const wchar_t *dir)
{
    wchar_t *buffer = (wchar_t *)malloc(MAX_CMD * sizeof(wchar_t));
    if (!buffer) {
        return;
    }
    DWORD used = GetEnvironmentVariableW(L"PATH", NULL, 0);
    swprintf(buffer, MAX_CMD, L"%s", dir);
    if (used > 0) {
        size_t at = wcslen(buffer);
        buffer[at++] = L';';
        GetEnvironmentVariableW(L"PATH", buffer + at, (DWORD)(MAX_CMD - at));
    }
    SetEnvironmentVariableW(L"PATH", buffer);
    free(buffer);
}

static int has_flag(int argc, wchar_t **argv, const wchar_t *flag)
{
    for (int i = 1; i < argc; ++i) {
        if (_wcsicmp(argv[i], flag) == 0) {
            return 1;
        }
    }
    return 0;
}

static const wchar_t *flag_value(int argc, wchar_t **argv, const wchar_t *flag)
{
    for (int i = 1; i < argc - 1; ++i) {
        if (_wcsicmp(argv[i], flag) == 0) {
            return argv[i + 1];
        }
    }
    return NULL;
}

int wmain(int argc, wchar_t **argv)
{
    wchar_t root[MAX_PATH];
    wchar_t path[MAX_PATH];
    wchar_t command[MAX_CMD];

    directory_of_self(root, MAX_PATH);

    /* bin/ holds the Qt and Natron DLLs. */
    swprintf(path, MAX_PATH, L"%s\\bin", root);
    prepend_path(path);

    swprintf(path, MAX_PATH, L"%s\\Plugins\\OFX\\Natron", root);
    set_env(L"OFX_PLUGIN_PATH", path);

    swprintf(path, MAX_PATH, L"%s\\Resources\\NatronAI-V2", root);
    set_env(L"NATRONAI_HOME", path);
    set_env(L"NATRON_PLUGIN_PATH", path);

    swprintf(path, MAX_PATH, L"%s\\Resources\\Fonts", root);
    set_env(L"NATRONAI_FONT_DIR", path);

    swprintf(path, MAX_PATH,
             L"%s\\Resources\\OpenColorIO-Configs\\blender\\config.ocio", root);
    if (PathFileExistsW(path)) {
        set_env(L"OCIO", path);
    }

    const wchar_t *queue = flag_value(argc, argv, L"--queue");
    if (queue) {
        set_env(L"NATRONAI_QUEUE_DIR", queue);
    }

    int watcher = has_flag(argc, argv, L"--watcher");
    int gui = !watcher || has_flag(argc, argv, L"--gui");

    if (watcher && !gui) {
        /* Headless: NatronRenderer runs the watcher script and blocks. */
        if (has_flag(argc, argv, L"--once")) {
            set_env(L"NATRONAI_ONCE", L"1");
        }
        swprintf(command, MAX_CMD,
                 L"\"%s\\bin\\NatronRenderer.exe\" -t \"%s\\Resources\\NatronAI-V2\\watcher_main.py\"",
                 root, root);
    } else {
        if (watcher) {
            set_env(L"NATRONAI_WATCHER_AUTOSTART", L"1");
        }
        swprintf(command, MAX_CMD, L"\"%s\\bin\\Natron.exe\"", root);
        /* Forward arguments Natron itself understands. */
        for (int i = 1; i < argc; ++i) {
            if (_wcsicmp(argv[i], L"--watcher") == 0 ||
                _wcsicmp(argv[i], L"--gui") == 0 ||
                _wcsicmp(argv[i], L"--once") == 0) {
                continue;
            }
            if (_wcsicmp(argv[i], L"--queue") == 0) {
                ++i;                       /* skip its value too */
                continue;
            }
            wcscat_s(command, MAX_CMD, L" \"");
            wcscat_s(command, MAX_CMD, argv[i]);
            wcscat_s(command, MAX_CMD, L"\"");
        }
    }

    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    ZeroMemory(&si, sizeof(si));
    si.cb = sizeof(si);
    ZeroMemory(&pi, sizeof(pi));

    if (!CreateProcessW(NULL, command, NULL, NULL, TRUE,
                        0, NULL, root, &si, &pi)) {
        wchar_t message[MAX_CMD];
        swprintf(message, MAX_CMD,
                 L"Could not start Natron AI V2.\n\nCommand:\n%s\n\nError %lu.",
                 command, GetLastError());
        MessageBoxW(NULL, message, L"Natron AI V2", MB_ICONERROR | MB_OK);
        return 1;
    }

    DWORD code = 0;
    if (watcher && !gui) {
        /* Headless mode is a console job: stay attached and pass the code on. */
        WaitForSingleObject(pi.hProcess, INFINITE);
        GetExitCodeProcess(pi.hProcess, &code);
    }
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return (int)code;
}
