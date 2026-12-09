extern int preference_enabled(void);
static int record(int mode) { return mode == 1 ? SELECTED : DEFAULT; }
int open_view(int mode) {
    if (mode != 0 && mode != 1) return CONFIG_ERROR;
    if (!preference_enabled()) return DEFAULT;
    return record(mode);
}
