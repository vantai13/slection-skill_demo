static int record(int mode) { return mode == 1 ? SELECTED : DEFAULT; }
int open_view(int mode) {
    if (mode != 0 && mode != 1) return CONFIG_ERROR;
    return record(mode);
}
