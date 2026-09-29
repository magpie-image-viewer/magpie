# Contributing

Thank you for your interest in Magpie. Bug reports, test results from other cameras and platforms, and pull requests are welcome.

## Reporting a problem

Open an issue and include:

- what you ran (the command line, or what you did in the viewer) and what happened;
- your operating system, Python version, and the output of these checks, run from the repository root:
  ```sh
  python -c "from field import tjdec; print(tjdec.available)"
  python -c "from field import boxbackend as b; print(b.describe(b.resolve('auto')))"
  python -c "from field import subject; print(subject.available())"
  ```
- the camera body and firmware version, if the problem is with a particular CR3 file.

**Do not attach raw files or full EXIF dumps to a public issue without checking them first.** CR3 files and exiftool output contain the camera and lens serial numbers, and may contain your name (the "owner" field) and GPS positions. Remove them, or share the file privately.

Reports from Windows and macOS are especially useful: the code is written for them, but they are less tested than Linux.

## Pull requests

1. Fork the repository and create a branch for your change.
2. Keep one logical change per commit, with a commit message in plain English that says what changed and why.
3. Follow the rules in [CLAUDE.md](CLAUDE.md#rules). They apply to people as much as to coding agents. In short:
   - raw files are read only, in code and in tests;
   - no absolute paths or personal data in tracked files; use `field/paths.py` and its environment variables;
   - the runtime stays cross-platform (Linux, Windows, macOS; GCC, Clang, MSVC) and does not need a particular GPU;
   - no scipy or scikit-learn;
   - the runtime (`af_viewer.py`, `af_field.py`, `field/`, `viewer/`) does not import from `core/`, `analysis-scripts/`, `parked/` or `tools/`;
   - a change to focus values, bands or detector output bumps `CACHE_V` or `MODEL_V` (see [docs/viewer/DEVELOPMENT.md](docs/viewer/DEVELOPMENT.md)).
4. Before you open the pull request, run:
   ```sh
   python -m py_compile <the files you changed>
   python tools/check_imports.py
   ```
   and, for changes to the viewer or `field/`, start a test server on a spare port with a scratch `--state-dir` and check the change in a browser.
5. Describe in the pull request how you tested the change, and on which platform.

## Code style

- Python 3.14, numpy for numeric work. Match the style of the surrounding code.
- New source files start with `# SPDX-License-Identifier: GPL-3.0-or-later` (`/* ... */` in C, `<!-- ... -->` in HTML).
- Documentation and comments are in plain English. Say what the code does and why, with units.

## Ratings and research data

Your own focus ratings (`field/_viewer/ratings_user.csv`) stay on your machine; git ignores them. If you want to contribute ratings to improve the focus model, open an issue first so that the format and the camera settings can be agreed.

## License

By contributing, you agree that your contribution is licensed under the GNU General Public License, version 3 or (at your option) any later version, the same license as the rest of the project. See [LICENSE](LICENSE).
