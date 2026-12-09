#include <stdint.h>
#include <stddef.h>
#include "lcms2.h"
int LLVMFuzzerTestOneInput(const uint8_t *data, size_t size) {
    if (size < 2) {
        return 0;
    }
    const void *mem = (const void *)data;
    cmsUInt32Number size_param = *((const cmsUInt32Number *)(data + size - sizeof(cmsUInt32Number)));
    cmsHPROFILE profile = cmsOpenProfileFromMem(mem, size_param);
    if (profile) {
        cmsCloseProfile(profile);
    }
    return 0;
}
