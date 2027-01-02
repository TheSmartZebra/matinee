/* Starts Matinee inside its own process, so that macOS sees one app with its own name, icon and window. */
typedef unsigned long size_t;
extern void *dlopen(const char *, int), *dlsym(void *, const char *);
extern const char *dlerror(void);
extern int setenv(const char *, const char *, int), unsetenv(const char *), snprintf(char *, size_t, const char *, ...);
extern int _NSGetExecutablePath(char *, unsigned *);
extern char *strrchr(const char *, int), *realpath(const char *, char *);
extern size_t strlen(const char *);
extern long write(int, const void *, size_t);
#ifdef __arm64__
#define ARCH "arm64"
#else
#define ARCH "x86_64"
#endif

int main(int argc, char **argv) {
    static char raw[4096], res[4096], buf[12400];
    unsigned n = sizeof raw;
    if (_NSGetExecutablePath(raw, &n) || !realpath(raw, res)) return 1;
    for (int i = 0; i < 2; i++) *strrchr(res, '/') = 0;          /* .../Contents */
    snprintf(res + strlen(res), 16, "/Resources");
    snprintf(buf, sizeof buf, "%s/" ARCH "/python", res);
    setenv("PYTHONHOME", buf, 1);
    snprintf(buf, sizeof buf, "%s:%s/" ARCH "/lib", res, res);
    setenv("PYTHONPATH", buf, 1);
    setenv("PYTHONNOUSERSITE", "1", 1);
    setenv("PYTHONDONTWRITEBYTECODE", "1", 1);
    setenv("PYTHONUTF8", "1", 1);
    setenv("ORT_DISABLE_TELEMETRY", "1", 1);
    snprintf(buf, sizeof buf, "%s/" ARCH "/python/lib/libpython3.12.dylib", res);
    void *lib = dlopen(buf, 10);                                  /* RTLD_NOW | RTLD_GLOBAL */
    int (*run)(int, char **) = lib ? (int (*)(int, char **))dlsym(lib, "Py_BytesMain") : 0;
    if (!run) { const char *e = dlerror(); write(2, e, strlen(e)); write(2, "\n", 1); return 1; }
    static char *args[64] = {0, "-P", "-m", "matinee"};
    int c = 4;
    args[0] = argv[0];
    for (int i = 1; i < argc && c < 63; i++) args[c++] = argv[i];
    return run(c, args);
}
