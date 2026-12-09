/* Reads one file and passes its bytes to the harness entry, like a fuzzer replay. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

int ToyFuzzerTestOneInput(const uint8_t *data, size_t size);

int main(int argc, char **argv) {
    if (argc != 2) {
        fprintf(stderr, "usage: %s FILE\n", argv[0]);
        return 2;
    }
    FILE *file = fopen(argv[1], "rb");
    if (file == NULL) return 2;
    fseek(file, 0, SEEK_END);
    long size = ftell(file);
    fseek(file, 0, SEEK_SET);
    uint8_t *data = malloc(size > 0 ? (size_t)size : 1);
    if (data == NULL || fread(data, 1, (size_t)size, file) != (size_t)size) {
        fclose(file);
        return 2;
    }
    fclose(file);
    ToyFuzzerTestOneInput(data, (size_t)size);
    free(data);
    return 0;
}
