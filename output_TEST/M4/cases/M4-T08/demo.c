static int record(int mode) { return mode == 1 ? SELECTED : DEFAULT; }
int open_view(int mode) { return record(mode); }
