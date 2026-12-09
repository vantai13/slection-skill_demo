#include "toylib.h"

int ToyFuzzerTestOneInput(const uint8_t *data, size_t size) {
    toy_info info;
    if (toy_load(data, size, &info) == 0) toy_free(&info);
    return 0;
}
