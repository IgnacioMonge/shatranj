#ifndef NETCHESSZX_COMMON_UPDATE_MANIFEST_H
#define NETCHESSZX_COMMON_UPDATE_MANIFEST_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SHATRANJ_UPDATE_TARGET_CLASSIC 0u
#define SHATRANJ_UPDATE_TARGET_NEXT 1u

#define SHATRANJ_UPDATE_MAX_FILES 3u
#define SHATRANJ_UPDATE_VERSION_MAX 15u
#define SHATRANJ_UPDATE_FILENAME_MAX 12u
#define SHATRANJ_UPDATE_MANIFEST_MAX 512u
#define SHATRANJ_UPDATE_LINE_MAX 96u

#define SHATRANJ_UPDATE_CLASSIC_FILE_MAX 524288UL
#define SHATRANJ_UPDATE_NEXT_FILE_MIN 512UL
#define SHATRANJ_UPDATE_NEXT_FILE_MAX 1048576UL

typedef struct {
    uint16_t major;
    uint16_t minor;
    uint16_t patch;
    uint8_t is_dev;
} shatranj_version_t;

typedef struct {
    char name[SHATRANJ_UPDATE_FILENAME_MAX + 1u];
    uint32_t size;
    uint8_t sha256[32];
} shatranj_update_file_t;

typedef struct {
    char version[SHATRANJ_UPDATE_VERSION_MAX + 1u];
    uint8_t file_count;
    shatranj_update_file_t files[SHATRANJ_UPDATE_MAX_FILES];
} shatranj_update_manifest_t;

/* Parse major.minor[.patch][-dev...]. Returns 1 on valid syntax, 0 otherwise. */
uint8_t shatranj_version_parse(const char *text, shatranj_version_t *out);

/* Return 1 iff remote_ver is a valid non-dev release strictly newer than
   current_ver (including graduating from X.Y.Z-dev* to X.Y.Z). */
uint8_t shatranj_version_is_newer(const char *current_ver,
                                  const char *remote_ver);

/* Parse and validate a plain-text update manifest for TARGET.
   Returns 1 on success (populating OUT), 0 on any format or allowlist error. */
uint8_t shatranj_update_manifest_parse(const char *buf, uint16_t len,
                                       uint8_t target,
                                       shatranj_update_manifest_t *out);

#ifdef __cplusplus
}
#endif

#endif
