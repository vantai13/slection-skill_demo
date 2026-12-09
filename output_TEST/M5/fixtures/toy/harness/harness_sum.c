#include "toylib.h"

int ToyFuzzerTestOneInput(const uint8_t *data, size_t size) {
    (void)toy_checksum(data, size);
    return 0;
}
