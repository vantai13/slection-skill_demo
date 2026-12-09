#include <string.h>
#include "toylib.h"

int ToyFuzzerTestOneInput(const uint8_t *data, size_t size) {
    if (size < 4) return 0;
    uint32_t len;
    memcpy(&len, data + size - 4, sizeof len); /* length taken from the last 4 input bytes */
    toy_copy(data, len);
    return 0;
}
