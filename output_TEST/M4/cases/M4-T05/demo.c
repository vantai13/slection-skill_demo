static int record(int mode) { return mode == 1 ? SELECTED : DEFAULT; }
int open_view(int mode) {
#ifdef PREFERENCE_UI
    return record(mode);
#else
    return DEFAULT;
#endif
}
