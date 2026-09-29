#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that the viewer runtime does not import the research toolchain.

usage: python3 tools/check_imports.py

Static part: every import statement (module level and inside functions) of af_viewer.py and af_field.py,
followed through the repository's own modules, must not resolve to a file under core/, analysis-scripts/, parked/ or tools/.
Dynamic part: after importing af_viewer and af_field in a fresh interpreter, no loaded module may come from
those folders. Exit status 1 when either part finds one.
"""
import ast, os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENTRY = ['af_viewer.py', 'af_field.py']
BANNED = [os.path.join(ROOT, d) + os.sep for d in ('core', 'analysis-scripts', 'parked', 'tools')]


def resolve(name, pkg_dir=None, level=0):
    """repository file of module `name` (absolute, or relative to pkg_dir), or None when it is not ours"""
    base = ROOT
    if level:
        base = pkg_dir
        for _ in range(level - 1):
            base = os.path.dirname(base)
    parts = name.split('.') if name else []
    p = os.path.join(base, *parts)
    for cand in (p + '.py', os.path.join(p, '__init__.py')):
        if os.path.isfile(cand):
            return cand
    return None


def imports(path):
    """(importing file, module file) pairs of one source file"""
    tree = ast.parse(open(path, encoding='utf-8').read(), path)
    d = os.path.dirname(path)
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                f = resolve(a.name)
                if f:
                    yield f
        elif isinstance(n, ast.ImportFrom):
            f = resolve(n.module or '', d, n.level)
            if f:
                yield f
            for a in n.names:            # from pkg import module
                g = resolve(((n.module + '.') if n.module else '') + a.name, d, n.level)
                if g:
                    yield g


def static():
    seen, todo, bad = set(), [os.path.join(ROOT, e) for e in ENTRY], []
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        for f in imports(p):
            if any(f.startswith(b) for b in BANNED):
                bad.append((os.path.relpath(p, ROOT), os.path.relpath(f, ROOT)))
            elif f not in seen:
                todo.append(f)
    return sorted(seen), bad


def dynamic():
    code = ('import sys; sys.path.insert(0, %r); import af_viewer, af_field; '
            'print("\\n".join(sorted(getattr(m, "__file__", None) or "" for m in list(sys.modules.values()))))' % ROOT)
    r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=ROOT,
                       env=dict(os.environ, MAGPIE_SUBJECT='0'))
    if r.returncode:
        return None, r.stderr.strip().splitlines()[-1:]
    files = [os.path.abspath(f) for f in r.stdout.split('\n') if f]
    return files, [os.path.relpath(f, ROOT) for f in files if any(f.startswith(b) for b in BANNED)]


def main():
    closure, bad = static()
    print(f'static: {len(closure)} repository modules in the import closure of {", ".join(ENTRY)}')
    for a, b in bad:
        print(f'  {a} imports {b}')
    files, dbad = dynamic()
    if files is None:
        print(f'dynamic: import failed: {dbad}')
        return 1
    print(f'dynamic: {sum(f.startswith(ROOT) for f in files)} repository modules loaded after import')
    for f in dbad:
        print(f'  loaded {f}')
    ok = not bad and not dbad
    print('OK: nothing from core/, analysis-scripts/, parked/ or tools/' if ok else 'FAIL')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
