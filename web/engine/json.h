// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/json.h - the JSON text the engine's C++ glue returns (frame.cpp, rawframe.cpp): one flat object, NaN and
// infinities written as null (the native reference writes NaN as null too), numbers with 17 significant digits (the
// same double after parsing)
#pragma once
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

namespace mw {

struct Json {
    std::string s = "{";
    void key(const char *k)
    {
        if (s.size() > 1)
            s += ',';
        s += '"';
        s += k;
        s += "\":";
    }
    void num(const char *k, double v)
    {
        key(k);
        put(v);
    }
    void put(double v)
    {
        if (!std::isfinite(v)) {
            s += "null";
            return;
        }
        char b[40];
        snprintf(b, sizeof b, "%.17g", v);
        s += b;
    }
    void raw(const char *k, const std::string &v) // v: JSON text of its own (an object or an array)
    {
        key(k);
        s += v;
    }
    void boolean(const char *k, bool v)
    {
        key(k);
        s += v ? "true" : "false";
    }
    void integer(const char *k, long v)
    {
        key(k);
        s += std::to_string(v);
    }
    void str(const char *k, const std::string &v)
    {
        key(k);
        s += '"';
        for (char c : v) {
            if (c == '"' || c == '\\')
                s += '\\';
            if ((unsigned char)c >= 0x20)
                s += c;
        }
        s += '"';
    }
    void floats(const char *k, const std::vector<float> &v)
    {
        key(k);
        s += '[';
        for (size_t i = 0; i < v.size(); i++) {
            if (i)
                s += ',';
            put(v[i]);
        }
        s += ']';
    }
    std::string done_str() const { return s + "}"; } // the object's text, for raw() of an enclosing one
    char *done()
    {
        s += '}';
        char *p = (char *)malloc(s.size() + 1);
        memcpy(p, s.c_str(), s.size() + 1);
        return p;
    }
};

} // namespace mw
