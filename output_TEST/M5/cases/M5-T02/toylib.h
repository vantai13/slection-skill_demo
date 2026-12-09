/* Toy image library used as M5 test data (Claude, 09/12/2026).
 * Two planted out-of-bounds reads exist on purpose: toy_load and toy_checksum. */
#ifndef TOYLIB_H
#define TOYLIB_H
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint16_t count;
    uint8_t *records;
} toy_info;

/* Copies len bytes of buf. Contract: buf holds at least len readable bytes. */
int toy_copy(const uint8_t *buf, size_t len);

/* Parses a TOY1 image of len bytes. Contract: buf holds at least len readable bytes. */
int toy_load(const uint8_t *buf, size_t len, toy_info *out);
void toy_free(toy_info *info);

/* Checksum of len bytes. Contract: buf holds at least len readable bytes. */
uint32_t toy_checksum(const uint8_t *buf, size_t len);
#endif
