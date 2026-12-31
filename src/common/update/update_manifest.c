#include "common/update/update_manifest.h"

#include <string.h>

static uint8_t parse_u16_part(const char *p, uint16_t *out_val,
                              const char **out_next)
{
    uint16_t val = 0u;

    if (*p < '0' || *p > '9') {
        return 0u;
    }
    if (*p == '0' && p[1] >= '0' && p[1] <= '9') {
        return 0u;
    }
    while (*p >= '0' && *p <= '9') {
        uint8_t d = (uint8_t)(*p - '0');
        if (val > 6553u || (val == 6553u && d > 5u)) {
            return 0u;
        }
        val = (uint16_t)((((val << 2) + val) << 1) + d);
        ++p;
    }
    *out_val = val;
    *out_next = p;
    return 1u;
}

static uint8_t is_alnum(uint8_t c)
{
    return (uint8_t)((c >= '0' && c <= '9') ||
                     (c >= 'A' && c <= 'Z') ||
                     (c >= 'a' && c <= 'z'));
}

uint8_t shatranj_version_parse(const char *text, shatranj_version_t *out)
{
    const char *p = text;
    uint16_t major = 0u;
    uint16_t minor = 0u;
    uint16_t patch = 0u;
    uint8_t is_dev = 0u;

    if (text == 0 || out == 0) {
        return 0u;
    }
    if (!parse_u16_part(p, &major, &p) || *p != '.') {
        return 0u;
    }
    ++p;
    if (!parse_u16_part(p, &minor, &p)) {
        return 0u;
    }
    if (*p == '.') {
        ++p;
        if (!parse_u16_part(p, &patch, &p)) {
            return 0u;
        }
    }
    if (*p != '\0') {
        if (p[0] != '-' || p[1] != 'd' || p[2] != 'e' || p[3] != 'v') {
            return 0u;
        }
        p += 4;
        if (!is_alnum((uint8_t)*p)) {
            return 0u;
        }
        while (*p != '\0') {
            if (!is_alnum((uint8_t)*p)) {
                return 0u;
            }
            ++p;
        }
        is_dev = 1u;
    }
    out->major = major;
    out->minor = minor;
    out->patch = patch;
    out->is_dev = is_dev;
    return 1u;
}

uint8_t shatranj_version_is_newer(const char *current_ver,
                                  const char *remote_ver)
{
    shatranj_version_t cur;
    shatranj_version_t rem;

    if (!shatranj_version_parse(current_ver, &cur) ||
        !shatranj_version_parse(remote_ver, &rem)) {
        return 0u;
    }
    if (rem.is_dev != 0u) {
        return 0u;
    }
    if (rem.major != cur.major) {
        return (uint8_t)(rem.major > cur.major);
    }
    if (rem.minor != cur.minor) {
        return (uint8_t)(rem.minor > cur.minor);
    }
    if (rem.patch != cur.patch) {
        return (uint8_t)(rem.patch > cur.patch);
    }
    return cur.is_dev;
}

static uint8_t hex_nibble(uint8_t c, uint8_t *out)
{
    if (c >= '0' && c <= '9') {
        *out = (uint8_t)(c - '0');
        return 1u;
    }
    if (c >= 'a' && c <= 'f') {
        *out = (uint8_t)(10u + (c - 'a'));
        return 1u;
    }
    return 0u;
}

static uint8_t target_file_mask(const char *name, uint8_t target)
{
    if (target == SHATRANJ_UPDATE_TARGET_CLASSIC &&
        strcmp(name, "SHATRANJ.tap") == 0) {
        return 1u;
    }
    if (target == SHATRANJ_UPDATE_TARGET_NEXT &&
        strcmp(name, "SHATRANJ.nex") == 0) {
        return 1u;
    }
    return 0u;
}

static uint8_t read_line(const char *buf, uint16_t len, uint16_t *pos,
                         char *line, uint8_t *line_len)
{
    uint16_t start = *pos;
    uint16_t cur = start;
    uint8_t n;

    while (cur < len && buf[cur] != '\n') {
        if (buf[cur] == '\0') {
            return 0u;
        }
        if (buf[cur] == '\r') {
            if (cur + 1u >= len || buf[cur + 1u] != '\n') {
                return 0u;
            }
            break;
        }
        ++cur;
    }
    if ((uint16_t)(cur - start) > SHATRANJ_UPDATE_LINE_MAX || cur == start) {
        return 0u;
    }
    n = (uint8_t)(cur - start);
    memcpy(line, buf + start, n);
    line[n] = '\0';
    *line_len = n;
    if (cur < len && buf[cur] == '\r') {
        ++cur;
    }
    if (cur < len && buf[cur] == '\n') {
        ++cur;
    }
    *pos = cur;
    return 1u;
}

static uint8_t parse_file_line(const char *line, uint8_t line_len,
                               uint8_t target, uint8_t *seen_mask,
                               shatranj_update_file_t *out_file)
{
    const char *p = line;
    uint8_t name_len = 0u;
    uint32_t size = 0u;
    uint8_t digits = 0u;
    uint32_t min_size;
    uint32_t max_size;
    uint8_t bit;
    uint8_t i;

    if (line_len < 72u || p[0] != 'F' || p[1] != ' ') {
        return 0u;
    }
    p += 2;
    while (p[name_len] != '\0' && p[name_len] != ' ') {
        if (name_len >= SHATRANJ_UPDATE_FILENAME_MAX) {
            return 0u;
        }
        out_file->name[name_len] = p[name_len];
        ++name_len;
    }
    if (name_len == 0u || p[name_len] != ' ') {
        return 0u;
    }
    out_file->name[name_len] = '\0';
    bit = target_file_mask(out_file->name, target);
    if (bit == 0u || (*seen_mask & bit) != 0u) {
        return 0u;
    }
    *seen_mask |= bit;

    p += name_len + 1u;
    if (*p < '1' || *p > '9') {
        return 0u;
    }
    min_size = target == SHATRANJ_UPDATE_TARGET_NEXT
        ? SHATRANJ_UPDATE_NEXT_FILE_MIN : 1UL;
    max_size = target == SHATRANJ_UPDATE_TARGET_NEXT
        ? SHATRANJ_UPDATE_NEXT_FILE_MAX : SHATRANJ_UPDATE_CLASSIC_FILE_MAX;
    while (*p >= '0' && *p <= '9') {
        if (++digits > 7u) {
            return 0u;
        }
        size = (((size << 2) + size) << 1) + (uint32_t)(uint8_t)(*p - '0');
        if (size > max_size) {
            return 0u;
        }
        ++p;
    }
    if (*p != ' ' || size < min_size) {
        return 0u;
    }
    ++p;
    out_file->size = size;

    for (i = 0u; i < 32u; ++i) {
        uint8_t hi = 0u;
        uint8_t lo = 0u;

        if (!hex_nibble((uint8_t)p[0], &hi) || !hex_nibble((uint8_t)p[1], &lo)) {
            return 0u;
        }
        out_file->sha256[i] = (uint8_t)((hi << 4) | lo);
        p += 2;
    }
    return (uint8_t)(*p == '\0');
}

uint8_t shatranj_update_manifest_parse(const char *buf, uint16_t len,
                                       uint8_t target,
                                       shatranj_update_manifest_t *out)
{
    char line[SHATRANJ_UPDATE_LINE_MAX + 1u];
    uint16_t pos = 0u;
    uint8_t line_len = 0u;
    shatranj_version_t ver;
    uint8_t expected_count;
    uint8_t expected_mask;
    uint8_t seen_mask = 0u;
    uint8_t i;

    if (out == 0) {
        return 0u;
    }
    memset(out, 0, sizeof(*out));
    if (buf == 0 || len == 0u || len > SHATRANJ_UPDATE_MANIFEST_MAX) {
        return 0u;
    }
    if (target == SHATRANJ_UPDATE_TARGET_CLASSIC) {
        expected_count = 1u;
        expected_mask = 1u;
    } else if (target == SHATRANJ_UPDATE_TARGET_NEXT) {
        expected_count = 1u;
        expected_mask = 1u;
    } else {
        return 0u;
    }

    if (!read_line(buf, len, &pos, line, &line_len) ||
        strcmp(line, "SHATRANJ-UPD 1") != 0) {
        goto fail;
    }
    if (!read_line(buf, len, &pos, line, &line_len) ||
        line_len < 5u || line[0] != 'V' || line[1] != ' ' ||
        (uint8_t)(line_len - 2u) > SHATRANJ_UPDATE_VERSION_MAX ||
        !shatranj_version_parse(line + 2u, &ver) || ver.is_dev != 0u) {
        goto fail;
    }
    memcpy(out->version, line + 2u, (size_t)(line_len - 1u));

    for (i = 0u; i < expected_count; ++i) {
        if (!read_line(buf, len, &pos, line, &line_len) ||
            !parse_file_line(line, line_len, target, &seen_mask,
                             &out->files[i])) {
            goto fail;
        }
    }
    if (pos != len || seen_mask != expected_mask) {
        goto fail;
    }
    out->file_count = expected_count;
    return 1u;

fail:
    memset(out, 0, sizeof(*out));
    return 0u;
}
