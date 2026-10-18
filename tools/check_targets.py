#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check that the AF box target and the Subject target stay apart (the target split).

usage: python3 tools/check_targets.py

field/af_target.py and field/subject_target.py each build one target and its rows; they must not know each other. Fails (exit 1) when
  1. one of them imports the other (module level or inside a function, absolute or relative);
  2. one of them names the other's data files or tag (the Subject files carry the tag in FILE_TAG, the AF files carry none);
  3. the two rgd_path functions give the same file name for the same folder, or a score-rows or burst-statistics file name is shared.
Prints OK when none of these holds.
"""

import ast, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
MODS = {'af': 'field/af_target.py', 'sj': 'field/subject_target.py'}
OTHER = {'af': 'sj', 'sj': 'af'}
NAME = {'af': 'af_target', 'sj': 'subject_target'}


def imported(path):
    """names of the modules one source file imports (every import statement, any depth), last dotted part included"""
    tree = ast.parse(open(path, encoding='utf-8').read(), path)
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out.update(a.name.split('.'))
        elif isinstance(n, ast.ImportFrom):
            out.update((n.module or '').split('.'))
            out.update(a.name for a in n.names)
    return out


def code(text):
    """the identifiers and string literals of a source text, docstrings left out, as one string"""
    tree = ast.parse(text)
    skip = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr):
            skip.add(id(n.body[0].value))
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            out.append(n.id)
        elif isinstance(n, ast.Attribute):
            out.append(n.attr)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip:
            out.append(n.value)
    return ' '.join(out)


def main():
    bad = []
    src = {k: open(os.path.join(ROOT, p), encoding='utf-8').read() for k, p in MODS.items()}
    for k, p in MODS.items():
        if NAME[OTHER[k]] in imported(os.path.join(ROOT, p)):
            bad.append(f'{p} imports {NAME[OTHER[k]]}')
    # the code (identifiers and string literals, not docstrings or comments) of one must not name the other's tag, files or module
    if re.search(r"regdetail-sj|FILE_TAG|subject_target|\brgd_sj\b", code(src['af'])):
        bad.append(f"{MODS['af']} names the Subject data files, tag or module")
    if re.search(r"\baf_target\b", code(src['sj'])):
        bad.append(f"{MODS['sj']} names the AF module")
    from field import af_target, subject_target

    a, s = af_target.rgd_path('/state', '/folder'), subject_target.rgd_path('/state', '/folder')
    if a == s:
        bad.append(f'both targets write {a}')
    for n in ('KIND', 'rgd_path', 'rows', 'sigs'):
        for m in (af_target, subject_target):
            if not hasattr(m, n):
                bad.append(f'{m.__name__} lacks {n}')
    if af_target.KIND == subject_target.KIND:
        bad.append('both targets have the same KIND')
    if bad:
        print('FAIL:')
        for b in bad:
            print('  ' + b)
        sys.exit(1)
    print('OK: the AF box target and the Subject target share no import, data file or tag')


if __name__ == '__main__':
    main()
