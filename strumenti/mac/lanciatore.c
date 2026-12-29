/* SCN.app: il lanciatore (4.38). Un vero programma per Mac (non uno script), firmato insieme all'app: cosi' macOS,
   la prima volta, mostra il suo avviso standard e in Privacy e sicurezza compare "Apri comunque".
   Fa una cosa sola: avvia Contents/Resources/avvio.sh con /bin/sh, passandogli gli argomenti. */
extern int _NSGetExecutablePath(char *buf, unsigned int *size);
extern int execv(const char *path, char *const argv[]);
extern unsigned long strlen(const char *s);
extern void *memcpy(void *d, const void *s, unsigned long n);
extern int puts(const char *s);

int main(int argc, char **argv) {
    char exe[4096]; unsigned int n = sizeof(exe);
    if (_NSGetExecutablePath(exe, &n) != 0) { puts("SCN: percorso troppo lungo"); return 1; }
    long L = (long)strlen(exe), cut = -1;
    for (long i = L - 1; i >= 0; i--) if (exe[i] == '/') { cut = i; break; }   /* .../Contents/MacOS */
    if (cut < 0) return 1;
    static const char tail[] = "/../Resources/avvio.sh";
    char script[4200];
    if (cut + (long)sizeof(tail) >= (long)sizeof(script)) return 1;
    memcpy(script, exe, (unsigned long)cut); memcpy(script + cut, tail, sizeof(tail));
    char *args[64]; int k = 0;
    args[k++] = "/bin/sh"; args[k++] = script;
    for (int i = 1; i < argc && k < 63; i++) args[k++] = argv[i];
    args[k] = 0;
    execv("/bin/sh", args);
    puts("SCN: non riesco ad avviare /bin/sh");
    return 1;
}
