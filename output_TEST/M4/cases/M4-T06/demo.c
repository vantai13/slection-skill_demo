static int record(int mode) { return mode == 1 ? SELECTED : DEFAULT; }
int open_default(void) { return record(0); }
int open_selected(void) { return record(1); }
