#ifndef SHATRANJ_TESTS_PC_CHECK_H
#define SHATRANJ_TESTS_PC_CHECK_H

#include <cstdio>

inline int failures = 0;

inline void check(bool ok, const char *label)
{
    if (!ok) {
        std::printf("FAIL: %s\n", label);
        ++failures;
    }
}

#endif // SHATRANJ_TESTS_PC_CHECK_H
