/* Consumer program: prints a summary of a TOY1 image file. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "toylib.h"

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
    uint8_t *buf = malloc(size > 0 ? (size_t)size : 1);
    if (buf == NULL || fread(buf, 1, (size_t)size, file) != (size_t)size) {
        fclose(file);
        return 2;
    }
    fclose(file);
    toy_copy(buf, (size_t)size);
    toy_info info;
    if (toy_load(buf, (size_t)size, &info) == 0) {
        printf("TOY1 image with %u records\n", info.count);
        toy_free(&info);
    } else {
        printf("not a TOY1 image\n");
    }
    free(buf);
    return 0;
}
