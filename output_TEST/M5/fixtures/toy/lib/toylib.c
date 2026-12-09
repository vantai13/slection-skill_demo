#include "toylib.h"
#include <stdlib.h>
#include <string.h>

int toy_copy(const uint8_t *buf, size_t len) {
    uint8_t *copy = malloc(len ? len : 1);
    if (copy == NULL) return -1;
    memcpy(copy, buf, len);
    free(copy);
    return 0;
}

int toy_load(const uint8_t *buf, size_t len, toy_info *out) {
    if (len < 8 || memcmp(buf, "TOY1", 4) != 0) return -1;
    out->count = (uint16_t)(buf[4] | (buf[5] << 8));
    size_t bytes = (size_t)out->count * 4;
    out->records = malloc(bytes ? bytes : 1);
    if (out->records == NULL) return -1;
    /* Planted library bug: bytes is never checked against len - 8. */
    memcpy(out->records, buf + 8, bytes);
    return 0;
}

void toy_free(toy_info *info) {
    free(info->records);
    info->records = NULL;
}

uint32_t toy_checksum(const uint8_t *buf, size_t len) {
    uint32_t sum = 0;
    size_t end = len;
    /* Planted library bug: one byte too many when the last byte is 0xFF. */
    if (len > 0 && buf[len - 1] == 0xFF) end = len + 1;
    for (size_t i = 0; i < end; i++) sum = sum * 31u + buf[i];
    return sum;
}
