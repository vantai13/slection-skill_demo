static int record(int mode) { return mode < 0 ? EMPTY : SELECTED; }
int open_view(int mode) {
    if (mode < 0) return CONFIG_ERROR;
    return record(mode);
}
