#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Set up the AF viewer's backends and start it in its best mode, on Linux, macOS or Windows.

    python3 launch.py [ROOT ...] [options] [-- VIEWER_OPTIONS]

Each run goes through these steps. Every step can be repeated at no cost: done work is kept.

  1. Python environment. The launcher uses R52_PY when set. Otherwise it uses the first existing
     virtual environment of $R52_DATA/_venv_gpu, $R52_DATA/_venv_det, $R52_DATA/_venv_viewer and
     <repo>/.venv. With none of them it creates one: $R52_DATA/_venv_viewer when R52_DATA is set,
     else <repo>/.venv. Missing packages (requirements-viewer.txt, onnxruntime, ncnn) are installed
     into that environment. The launcher never installs into a Python outside a virtual environment.
  2. System tools. It checks libjpeg-turbo (required), exiftool (recommended), cmake and a C/C++
     compiler (for the compiled parts), and prints the install command for this system when one
     is missing.
  3. Compiled kernels. It builds field/native (libr52fa, libr52fb) with cmake. The build runs
     incrementally, so an up-to-date build costs about a second.
  4. C++ sharpness library. It builds r52-sharplib (libsharp) in R52_SHARPLIB, or in the sibling
     checkout ../r52-sharplib. With --get-sharplib it clones that checkout first when missing.
  5. Subject detector. It checks for the model files in the models folder (R52_MODELS, else
     $R52_DATA/_models, else <repo>/models) and opens a session the way the viewer does.
     When no model is there, it offers to get one (asked on a terminal; --get-models says yes).
     Getting the models downloads the YOLO11 weights and exports the ONNX and ncnn files. The
     export tools (ultralytics and CPU torch, about 1-2 GB) go into their own environment,
     $R52_DATA/_venv_yolo_export or <repo>/.venv-yolo-export, so the viewer's environment stays small.
     The same step gets the two pose models of the subject-parts stage (eye, head, upper body;
     field/parts.py) into the models folder: RTMPose-m AP-10K for animals (a checked download) and
     YOLO11s-pose for people (downloaded and exported with the same export tools). It asks once for
     both kinds of model; --get-models says yes, R52_PARTS=0 skips the pose models.
     --get-models also gets the two small NanoTrack files (1.8 MB, a checked download, no export
     tools) of the Nano Tracker; R52_NANO=0 skips them.
  6. It prints a summary of the backends the viewer will use.
  7. It starts af_viewer.py in the foreground with --box-backend auto and --det-mode fast.
     Ctrl-C stops it.

Roots: the folders given on the command line, else R52_ROOTS (separated by os.pathsep:
':' on Linux and macOS, ';' on Windows), else R52_RAWS. With none of them, the viewer browses your home
folder and the folders you opened recently; its "Open folder..." button picks another one with the file
manager.

On Linux and macOS, ./viewer.sh start runs the same setup and then keeps the viewer running in the
background, with a log and a PID file (./viewer.sh stop, status, log).

Options after "--" go to af_viewer.py and win over the launcher's own choices, for example:
    python3 launch.py /data/cr3 -- --det-mode exact -j 8

The launcher uses only the Python standard library, so any Python 3.9 or newer can run it.
The virtual environment it creates needs Python 3.11 or newer (3.14 is the tested version).
"""
import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
WINDOWS = os.name == 'nt'
SHARPLIB_URL = 'https://github.com/r52-viewer/r52-sharplib.git'
DET_MODELS = ('yolo11m-seg.onnx', 'yolo11m_dyn640.onnx', 'yolo11m.onnx')
EXPORT_PT = 'yolo11m-seg.pt'
PARTS_MODELS = {'person': ('R52_PARTS_PERSON_MODEL', 'yolo11s-pose.onnx'),    # field/parts.py PERSON_MODEL
                'animal': ('R52_PARTS_ANIMAL_MODEL', 'rtmpose-m_ap10k.onnx')}  # field/parts.py ANIMAL_MODEL
MIN_PY = (3, 11)


# ---- output ----

def say(msg=''):
    print(msg, flush=True)


def step(title):
    say(f'\n== {title}')


def note(msg):
    say(f'   {msg}')


def run(cmd, cwd=None, env=None, quiet=False):
    """run cmd; -> exit code. quiet keeps stdout off the screen unless the command fails."""
    note('$ ' + ' '.join(str(c) for c in cmd))
    if not quiet:
        return subprocess.call([str(c) for c in cmd], cwd=cwd, env=env)
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, errors='replace')
    if p.returncode:
        say(p.stdout[-4000:])
    return p.returncode


# ---- system detection and install hints ----

def _os_release():
    try:
        text = Path('/etc/os-release').read_text()
    except OSError:
        return ''
    ids = []
    for line in text.splitlines():
        if line.startswith(('ID=', 'ID_LIKE=')):
            ids += line.split('=', 1)[1].strip('"').split()
    return ' '.join(ids)


def package_manager():
    """-> 'pacman', 'apt', 'dnf', 'zypper', 'brew', 'winget' or '' for the install hints"""
    if WINDOWS:
        return 'winget'
    if sys.platform == 'darwin':
        return 'brew'
    ids = _os_release()
    for key, pm in (('arch', 'pacman'), ('debian', 'apt'), ('ubuntu', 'apt'), ('fedora', 'dnf'),
                    ('rhel', 'dnf'), ('suse', 'zypper')):
        if key in ids:
            return pm
    for pm in ('pacman', 'apt', 'dnf', 'zypper'):
        if shutil.which(pm if pm != 'apt' else 'apt-get'):
            return pm
    return ''


# package names per tool and package manager
PACKAGES = {
    'turbojpeg': dict(pacman='libjpeg-turbo', apt='libturbojpeg0-dev', dnf='turbojpeg-devel',
                      zypper='libturbojpeg0', brew='jpeg-turbo', winget='libjpeg-turbo.libjpeg-turbo.VC'),
    'exiftool': dict(pacman='perl-image-exiftool', apt='libimage-exiftool-perl', dnf='perl-Image-ExifTool',
                     zypper='exiftool', brew='exiftool', winget='OliverBetz.ExifTool'),
    'cmake': dict(pacman='cmake', apt='cmake', dnf='cmake', zypper='cmake', brew='cmake', winget='Kitware.CMake'),
    'compiler': dict(pacman='base-devel', apt='build-essential', dnf='gcc gcc-c++ make', zypper='gcc gcc-c++ make',
                     brew='(run: xcode-select --install)',
                     winget='Microsoft.VisualStudio.2022.BuildTools (with the "Desktop development with C++" workload)'),
    'venv': dict(apt='python3-venv'),
    'git': dict(pacman='git', apt='git', dnf='git', zypper='git', brew='git', winget='Git.Git'),
}
INSTALL_CMD = dict(pacman='sudo pacman -S --needed {}', apt='sudo apt install {}', dnf='sudo dnf install {}',
                   zypper='sudo zypper install {}', brew='brew install {}', winget='winget install {}')


def install_hint(tool):
    pm = package_manager()
    pkg = PACKAGES.get(tool, {}).get(pm)
    if not pkg:
        return f'install {tool} with your system package manager'
    if pkg.startswith('('):
        return pkg[1:-1]
    return INSTALL_CMD[pm].format(pkg)


def has_compiler():
    if WINDOWS:
        return bool(shutil.which('cl') or shutil.which('gcc') or shutil.which('clang')
                    or Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'),
                            'Microsoft Visual Studio', 'Installer', 'vswhere.exe').exists())
    return bool(shutil.which('cc') or shutil.which('gcc') or shutil.which('clang'))


# ---- step 1: the Python environment ----

def venv_python(venv):
    return Path(venv, 'Scripts', 'python.exe') if WINDOWS else Path(venv, 'bin', 'python')


def data_dir():
    v = (os.environ.get('R52_DATA') or os.environ.get('R52_SSD') or '').strip()
    return Path(v).expanduser() if v else None


def in_venv(py):
    """True when interpreter py runs inside a virtual environment"""
    try:
        out = subprocess.run([str(py), '-c', 'import sys; print(sys.prefix != sys.base_prefix)'],
                             stdout=subprocess.PIPE, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False
    return out == 'True'


def py_version(py):
    try:
        out = subprocess.run([str(py), '-c', 'import sys; print(*sys.version_info[:3])'],
                             stdout=subprocess.PIPE, text=True, timeout=60).stdout.split()
        return tuple(int(x) for x in out)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def pick_python(args):
    """-> (python path, how it was chosen), creating a virtual environment when there is none"""
    if os.environ.get('R52_PY'):
        return Path(os.environ['R52_PY']), 'R52_PY'
    data = data_dir()
    cands = []
    if args.venv:
        cands.append(Path(args.venv).expanduser())
    else:
        if data:
            cands += [data / '_venv_gpu', data / '_venv_det', data / '_venv_viewer']
        cands.append(REPO / '.venv')
    for v in cands:
        if venv_python(v).exists():
            return venv_python(v), f'existing virtual environment {v}'
    target = cands[0] if args.venv else (data / '_venv_viewer' if data else REPO / '.venv')
    if args.no_install:
        return Path(sys.executable), 'the launcher\'s own Python (--no-install: no virtual environment created)'
    if sys.version_info[:2] < MIN_PY:
        note(f'warning: Python {platform.python_version()} is older than {MIN_PY[0]}.{MIN_PY[1]}; the packages may '
             f'not install. Run the launcher with a newer Python (3.14 is tested).')
    note(f'creating a virtual environment in {target}')
    if run([sys.executable, '-m', 'venv', target]) != 0 or not venv_python(target).exists():
        raise SystemExit(f'could not create the virtual environment {target}. '
                         f'Install the venv module ({install_hint("venv")}) or set R52_PY to a Python to use.')
    return venv_python(target), f'new virtual environment {target}'


def importable(py, *mods):
    code = 'import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in sys.argv[1:]) else 1)'
    return subprocess.call([str(py), '-c', code, *mods]) == 0


def pip_install(py, *spec):
    return run([py, '-m', 'pip', 'install', '--disable-pip-version-check', *spec], quiet=True) == 0


def ensure_packages(py, args):
    """install what the viewer needs into py's virtual environment; -> list of problems"""
    problems = []
    can_install = not args.no_install and in_venv(py)
    # matplotlib is in the requirements too, but only the report and plot code imports it
    if not importable(py, 'numpy', 'PIL', 'pandas'):
        if can_install:
            note('installing requirements-viewer.txt')
            if not pip_install(py, '-r', REPO / 'requirements-viewer.txt'):
                problems.append('pip could not install requirements-viewer.txt (see the output above)')
        else:
            problems.append(f'the viewer\'s packages are missing: {py} -m pip install -r requirements-viewer.txt')
    if args.no_detector:
        return problems
    if not importable(py, 'onnxruntime'):
        if can_install:
            note('installing onnxruntime (subject detector on the CPU)')
            if not pip_install(py, 'onnxruntime'):
                problems.append('pip could not install onnxruntime; the detector stays off')
        else:
            note('onnxruntime is not installed: the subject detector stays off')
    if not importable(py, 'ncnn') and can_install:
        note('installing ncnn (subject detector on a Vulkan GPU, used only when a GPU is found)')
        if not pip_install(py, 'ncnn'):
            note('ncnn has no wheel for this system: the detector uses onnxruntime')
    return problems


# ---- steps 3 and 4: the compiled parts ----

def cmake_build(src, build, defs, what):
    """configure and build src into build (Release); -> True when both steps succeed"""
    cfg = ['cmake', '-S', src, '-B', build, '-DCMAKE_BUILD_TYPE=Release'] + [f'-D{d}' for d in defs]
    if run(cfg, quiet=True) != 0:
        note(f'cmake could not configure {what}')
        return False
    if run(['cmake', '--build', build, '--config', 'Release', '-j', str(os.cpu_count() or 2)], quiet=True) != 0:
        note(f'the build of {what} failed')
        return False
    return True


def sharplib_checkout():
    """-> (checkout folder or None, why). None with a reason when R52_SHARPLIB names a library, not a checkout"""
    v = os.environ.get('R52_SHARPLIB', '').strip()
    if v == '0':
        return None, 'turned off (R52_SHARPLIB=0)'
    if v:
        p = Path(v).expanduser()
        if p.is_dir() and (p / 'CMakeLists.txt').exists():
            return p, 'R52_SHARPLIB'
        return None, f'R52_SHARPLIB={v} names a library or build folder; the launcher uses it as it is'
    return REPO.parent / 'r52-sharplib', 'the sibling checkout'


def build_all(args, tools):
    """steps 3 and 4; -> list of problems"""
    problems = []
    if args.no_build:
        note('skipped (--no-build)')
        return problems
    if not tools['cmake'] or not tools['compiler']:
        missing = [t for t in ('cmake', 'compiler') if not tools[t]]
        note(f'{" and ".join(missing)} not found: nothing is built, the viewer uses what is already there')
        return problems

    if os.environ.get('R52_NATIVE'):
        note(f'field/native: R52_NATIVE={os.environ["R52_NATIVE"]} is set, so the kernels are not built here')
    else:
        defs = ['R52FA_NATIVE=OFF'] if args.portable else ['R52FA_NATIVE=ON']
        note('field/native (libr52fa, libr52fb)' + (', portable' if args.portable else ', tuned for this CPU'))
        if not cmake_build(REPO / 'field' / 'native', REPO / 'field' / 'native' / 'build', defs, 'field/native'):
            problems.append('field/native did not build: the box backend falls back to numpy')

    sl, why = sharplib_checkout()
    if sl is None:
        note(f'r52-sharplib: {why}')
        return problems
    if not sl.exists() and args.get_sharplib:
        if not shutil.which('git'):
            problems.append(f'git is needed to clone r52-sharplib: {install_hint("git")}')
            return problems
        run(['git', 'clone', SHARPLIB_URL, sl])
    if not (sl / 'CMakeLists.txt').exists():
        note(f'r52-sharplib: no checkout at {sl}. Clone it with --get-sharplib, or set R52_SHARPLIB to a checkout.')
        return problems
    note(f'r52-sharplib at {sl} ({why})')
    if not cmake_build(sl, sl / 'build', ['SHARP_BUILD_TESTS=OFF'], 'r52-sharplib'):
        problems.append('r52-sharplib did not build: the box backend uses the Python kernels instead of libsharp')
    return problems


# ---- step 5: detector models ----

def models_dir():
    v = os.environ.get('R52_MODELS', '').strip()
    if v:
        return Path(v).expanduser()
    data = data_dir()
    return data / '_models' if data else REPO / 'models'


def have_model(d):
    if os.environ.get('R52_SUBJECT_MODEL'):
        m = Path(os.environ['R52_SUBJECT_MODEL'])
        return (m if m.is_absolute() else d / m).exists()
    return any((d / m).exists() for m in DET_MODELS)


def export_venv():
    data = data_dir()
    return data / '_venv_yolo_export' if data else REPO / '.venv-yolo-export'


def parts_model(d, kind):
    """the pose model file of kind ('person' or 'animal') the parts stage would load (env override or d)"""
    env, name = PARTS_MODELS[kind]
    m = Path(os.environ.get(env) or name)
    return m if m.is_absolute() else d / m


def missing_parts(d):
    """pose model kinds missing from d; none when the parts stage is turned off (R52_PARTS=0)"""
    if os.environ.get('R52_PARTS', '1') == '0':
        return []
    return [k for k in PARTS_MODELS if not parts_model(d, k).exists()]


NANO_FILES = ('nanotrack_backbone.onnx', 'nanotrack_head.onnx')      # field/nanotrack.py


def missing_nano(d):
    """NanoTrack files missing from d; none when the Nano Tracker is turned off (R52_NANO=0)"""
    if os.environ.get('R52_NANO', '1') == '0':
        return []
    return [f for f in NANO_FILES if not (d / f).exists()]


def fetch_nano(d):
    """get the NanoTrack files into d with tools/nanotrack_models.py (standard library only); -> problems"""
    if not missing_nano(d):
        return []
    note('Nano Tracker models: NanoTrackV3 from HonglinChu/SiamTrackers (code Apache-2.0; the weights carry no '
         'licence of their own and are not cleared for commercial use); see NOTICE')
    if run([Path(sys.executable), REPO / 'tools' / 'nanotrack_models.py', '--out', d]) != 0 or missing_nano(d):
        return ['getting the NanoTrack models failed (the Nano Tracker is not available without them)']
    return []


def want_models(args, d):
    """-> (get the detector models, get the pose models) into d; one question covers both"""
    det = not (have_model(d) and (d / 'yolo11m-seg.ncnn.param').exists())
    parts = bool(missing_parts(d))
    if not det and not parts:
        return False, False
    if args.get_models:
        return det, parts
    if args.no_install or not sys.stdin.isatty():
        return False, False
    det = det and not have_model(d)         # without the ncnn files alone, only --get-models exports them
    if not det and not parts:
        return False, False
    if det:
        note(f'no subject detector model in {d}; without one the viewer has no YOLO or Hybrid subject source')
    if parts:
        note(f'no pose model ({", ".join(missing_parts(d))}) in {d}; without them the AF+Subject band has no '
             f'eye, head or upper-body verdict')
    what = ' and '.join((['the YOLO11 detector models'] if det else []) + (['the pose models'] if parts else []))
    try:
        ans = input(f'   Get {what} now (downloads the export tools, about 1-2 GB, once)? [y/N] ')
    except EOFError:
        return False, False
    yes = ans.strip().lower() in ('y', 'yes')
    return det and yes, parts and yes


def export_python():
    """-> (Python of export_venv() with ultralytics and CPU torch, or None; problem or None). The export
    tools stay in their own environment, kept for later exports, not in the viewer's environment."""
    venv = export_venv()
    py = venv_python(venv)
    if py.exists() and importable(py, 'ultralytics'):
        return py, None
    note(f'export tools (ultralytics, CPU torch; about 1-2 GB) go into {venv}')
    if not py.exists() and run([sys.executable, '-m', 'venv', venv]) != 0:
        return None, f'could not create {venv}'
    if sys.platform != 'darwin':            # the CPU wheels of torch are enough and far smaller than the CUDA ones
        pip_install(py, 'torch', 'torchvision', '--index-url', 'https://download.pytorch.org/whl/cpu')
    if not pip_install(py, 'ultralytics'):
        return None, 'pip could not install ultralytics'
    return py, None


def export_models(d):
    """download the YOLO11 weights and export the ONNX and ncnn models into d; -> list of problems"""
    note('the YOLO11 weights are AGPL-3.0 (or an Ultralytics enterprise license); see NOTICE')
    py, why = export_python()
    if py is None:
        return [why]
    d.mkdir(parents=True, exist_ok=True)
    problems = []
    if not (d / EXPORT_PT).exists():     # ultralytics downloads the weights into the working folder
        run([py, '-c', f'from ultralytics import YOLO; YOLO({EXPORT_PT!r})'], cwd=d)
    if not (d / 'yolo11m-seg.onnx').exists():
        yolo = Path(py).with_name('yolo.exe' if WINDOWS else 'yolo')
        if run([yolo, 'export', f'model={EXPORT_PT}', 'format=onnx', 'imgsz=640', 'dynamic=True'], cwd=d) != 0:
            problems.append('the ONNX export failed')
    if not (d / 'yolo11m-seg.ncnn.param').exists():
        if run([py, REPO / 'tools' / 'det_export_ncnn.py', d / EXPORT_PT, '--out', d]) != 0:
            problems.append('the ncnn export failed (the detector still runs on onnxruntime)')
    return problems


def fetch_parts(d):
    """get the missing pose models of the parts stage into d with tools/parts_models.py; -> list of problems.
    The animal model is a plain checked download (this Python is enough); the person model is exported from
    the YOLO11s-pose weights with the export tools."""
    tool = REPO / 'tools' / 'parts_models.py'
    problems = []
    for kind in missing_parts(d):
        dst = parts_model(d, kind)
        if dst.parent != d or dst.name != PARTS_MODELS[kind][1]:
            problems.append(f'{PARTS_MODELS[kind][0]} names {dst}, which is missing; the launcher only fetches '
                            f'{PARTS_MODELS[kind][1]} into the models folder')
            continue
        if kind == 'animal':
            note('animal pose model: RTMPose-m AP-10K (MMPose code Apache-2.0; AP-10K annotations for '
                 'non-commercial use); see NOTICE')
            py = Path(sys.executable)
        else:
            note('person pose model: YOLO11s-pose (AGPL-3.0, or an Ultralytics enterprise license); see NOTICE')
            py, why = export_python()
            if py is None:
                problems.append(f'person pose model: {why}')
                continue
        if run([py, tool, '--out', d, f'--{kind}-only']) != 0 or not dst.exists():
            problems.append(f'getting {dst.name} failed (the parts stage runs without it)')
    return problems


# ---- step 6: probe the backends with the viewer's own code ----

PROBE = r'''
import json, os, sys
sys.path.insert(0, sys.argv[1])
out = {}
def grab(key, fn):
    try:
        out[key] = fn()
    except Exception as e:
        out[key] = {'error': f'{type(e).__name__}: {e}'}
def tj():
    from field import tjdec
    return {'available': bool(tjdec.available)}
def native():
    from field import native
    return {'available': bool(native.check()), 'reason': native.reason}
def box():
    from field import boxbackend
    info = boxbackend.resolve('auto')
    return {'name': info['name'], 'reason': info['reason'], 'line': boxbackend.describe(info),
            'sharplib': info['sharplib']}
def parts():
    from field import parts
    return {'available': bool(parts.can_run())}
def subj():
    from field import subject_cpu
    return {'available': bool(subject_cpu.available()), 'reason': subject_cpu.library_status()}
def det():
    if sys.argv[2] == 'off':
        return {'available': False, 'reason': 'turned off'}
    import af_field
    from field import subject
    sess = af_field.det_open('fast')
    info = dict(subject._info)
    r = {'available': sess is not None, 'providers': [str(p) for p in info.get('providers', [])],
         'model': str(info.get('model', info.get('path', '')))}
    try:
        import ncnn
        r['ncnn_gpus'] = int(ncnn.get_gpu_count())
    except Exception:
        r['ncnn_gpus'] = None
    return r
grab('turbojpeg', tj)
grab('native', native)
grab('box', box)
grab('subject_cpu', subj)
grab('detector', det)
grab('parts', parts)
sys.stdout.flush()
print('R52PROBE' + json.dumps(out, default=str))
'''


def probe(py, detector):
    p = subprocess.run([str(py), '-c', PROBE, str(REPO), 'off' if detector == 'off' else 'on'], cwd=REPO,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors='replace')
    for line in p.stdout.splitlines():
        if line.startswith('R52PROBE'):
            return json.loads(line[len('R52PROBE'):])
    say(p.stderr[-4000:])
    raise SystemExit(f'the backend probe failed under {py} (exit {p.returncode}); see the output above')


def ok(flag):
    return 'yes' if flag else 'NO '


def summary(res, tools, args, mdir):
    """print the summary; -> (detector on/off for the viewer, list of blocking problems)"""
    blocking = []
    tj = res['turbojpeg']
    if not tj.get('available'):
        blocking.append(f'libjpeg-turbo 3 is required and was not found: {install_hint("turbojpeg")}')
    say(f'   [{ok(tj.get("available"))}] libjpeg-turbo (required)')
    say(f'   [{ok(tools["exiftool"])}] exiftool (recommended)' +
        ('' if tools['exiftool'] else f': {install_hint("exiftool")}'))

    nat = res['native']
    say(f'   [{ok(nat.get("available"))}] compiled kernels libr52fa: {nat.get("reason") or nat.get("error", "")}')
    box = res['box']
    if 'error' in box:
        say(f'   [NO ] box backend: {box["error"]}')
        blocking.append(f'the box backend failed to load: {box["error"]}')
    else:
        sl = box['sharplib'] or {}
        say(f'   [{ok(sl.get("available"))}] C++ sharpness library libsharp: {sl.get("reason", "")}')
        say(f'   box backend: {box["name"]}  ({box["reason"]})')
    sc = res['subject_cpu']
    say(f'   [{ok(sc.get("available"))}] Camera subject source (libsharp Subject calls)' +
        ('' if sc.get('available') else f': {sc.get("reason") or sc.get("error", "")}'))

    det = res['detector']
    det_on = bool(det.get('available'))
    if det_on:
        prov = det.get('providers') or ['?']
        where = 'ncnn on the GPU' if str(prov[0]).startswith('ncnn') else f'onnxruntime ({prov[0]})'
        say(f'   [yes] subject detector: {where}, model {Path(det.get("model") or "?").name}')
        if det.get('ncnn_gpus') == 0:
            note('      (ncnn found no Vulkan GPU, so the detector runs on the CPU)')
    else:
        why = det.get('reason') or det.get('error') or ''
        if not why and not have_model(mdir):
            why = f'no model in {mdir}; run the launcher with --get-models (docs/getting-started/DETECTOR.md)'
        elif not why:
            why = 'onnxruntime or the model failed to load'
        say(f'   [NO ] subject detector: {why}. The viewer runs without it (AF box and Camera modes).')
    pt = res.get('parts') or {}
    if det_on and os.environ.get('R52_PARTS', '1') != '0':
        miss = missing_parts(mdir)
        why = pt.get('error') or (f'no {" or ".join(miss)} pose model in {mdir}; run the launcher with --get-models'
                                  if miss else '' if pt.get('available') else 'onnxruntime is missing')
        say(f'   [{ok(not why)}] subject parts (eye, head, upper body)' + (f': {why}' if why else ''))
    best = (box.get('name') == 'cpp' and sc.get('available') and det_on)
    say('\n   Best mode: ' + ('all backends are in place.' if best else
                              'not every backend is in place; the viewer falls back as listed above.'))
    return ('on' if det_on else 'off'), blocking


# ---- step 7: launch ----

def roots_from(args):
    roots = list(args.roots)
    if not roots:
        env = os.environ.get('R52_ROOTS') or os.environ.get('R52_RAWS') or ''
        for r in (x for x in env.split(os.pathsep) if x):
            if Path(r).expanduser().is_dir():
                roots.append(str(Path(r).expanduser()))
            else:
                note(f'skipping missing root: {r}')
    return roots


def port_free(host, port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def background_viewer(state_dir=None):
    """PID of a running viewer that ./viewer.sh start launched (its viewer.pid names a live af_viewer.py), else None.
    viewer.sh is Linux and macOS only; on Windows os.kill would end the process, so this is not checked there."""
    if WINDOWS:
        return None
    dirs = [os.environ.get('R52_STATE'), state_dir, REPO / 'field' / '_viewer']
    for d in dict.fromkeys(str(x) for x in dirs if x):
        try:
            pid = int((Path(d) / 'viewer.pid').read_text().strip())
            os.kill(pid, 0)
        except (OSError, ValueError):
            continue
        try:                                # a stale file may name a reused PID
            if b'af_viewer.py' not in Path(f'/proc/{pid}/cmdline').read_bytes():
                continue
        except OSError:
            pass                            # no /proc (macOS): trust the live PID
        return pid
    return None


def main():
    argv = sys.argv[1:]
    passthrough = []
    if '--' in argv:
        i = argv.index('--')
        argv, passthrough = argv[:i], argv[i + 1:]
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0],
                                 epilog='Options after "--" are passed to af_viewer.py.')
    ap.add_argument('roots', nargs='*', help='folders with CR3/JPG files (default: R52_ROOTS, else R52_RAWS, else the folders opened last time)')
    ap.add_argument('--check-only', action='store_true', help='set up and print the summary, do not start the viewer')
    ap.add_argument('--no-install', action='store_true', help='do not create a virtual environment or install packages')
    ap.add_argument('--no-build', action='store_true', help='do not build the compiled parts')
    ap.add_argument('--portable', action='store_true',
                    help='build field/native without -march=native, for a copy that runs on other CPUs')
    ap.add_argument('--get-sharplib', action='store_true', help=f'clone {SHARPLIB_URL} when the checkout is missing')
    ap.add_argument('--get-models', '--export-models', dest='get_models', action='store_true',
                    help='download and export the YOLO11 detector models, the pose models of the parts stage and the NanoTrack models '
                         'into the models folder when they are missing, without asking')
    ap.add_argument('--no-detector', action='store_true', help='skip the detector: no install, start with --detector off')
    ap.add_argument('--venv', help='virtual environment to use or create (default: see the description)')
    ap.add_argument('--host', default=os.environ.get('R52_HOST', '127.0.0.1'),
                    help='bind address (default R52_HOST, else 127.0.0.1: this computer only)')
    ap.add_argument('--lan', action='store_true', help='serve the whole local network (--host 0.0.0.0)')
    ap.add_argument('--port', type=int, default=int(os.environ.get('R52_PORT', '8052')),
                    help='port (default R52_PORT, else 8052)')
    ap.add_argument('--state-dir', default=os.environ.get('R52_STATE'),
                    help='the viewer\'s state folder (default R52_STATE, else field/_viewer)')
    ap.add_argument('--command-file', help=argparse.SUPPRESS)   # used by viewer.sh: write the command, do not start
    args = ap.parse_args(argv)
    host = '0.0.0.0' if args.lan else args.host

    say(f'r52 launcher: {REPO}  ({platform.system()} {platform.machine()}, launcher Python '
        f'{platform.python_version()})')
    problems = []

    step('1. Python environment')
    py, how = pick_python(args)
    ver = py_version(py)
    if ver is None:
        raise SystemExit(f'{py} does not run; set R52_PY to a working Python')
    note(f'{py} (Python {".".join(map(str, ver))}, {how})')
    if ver[:2] < MIN_PY:
        note(f'warning: the viewer needs Python {MIN_PY[0]}.{MIN_PY[1]} or newer')
    if not args.no_install and not in_venv(py):
        note('this Python is not a virtual environment, so the launcher installs nothing into it')
    problems += ensure_packages(py, args)

    step('2. System tools')
    tools = dict(exiftool=bool(shutil.which('exiftool')), cmake=bool(shutil.which('cmake')), compiler=has_compiler())
    for t in ('cmake', 'compiler'):
        note(f'{t}: ' + ('found' if tools[t] else f'missing ({install_hint(t)})'))
    note('exiftool: ' + ('found' if tools['exiftool'] else f'missing, recommended ({install_hint("exiftool")})'))

    step('3-4. Compiled kernels and the C++ sharpness library')
    problems += build_all(args, tools)

    step('5. Subject detector')
    mdir = models_dir()
    if args.no_detector:
        note('skipped (--no-detector)')
    else:
        note(f'models folder: {mdir}')
        get_det, get_parts = want_models(args, mdir)
        if get_det:
            problems += export_models(mdir)
        elif not have_model(mdir):
            note('no model found; --get-models downloads and exports it (see docs/getting-started/DETECTOR.md)')
        if get_parts:
            problems += fetch_parts(mdir)
        elif missing_parts(mdir):
            note(f'no pose model for the parts stage ({", ".join(missing_parts(mdir))}); --get-models gets them')
        if args.get_models:
            problems += fetch_nano(mdir)
        elif missing_nano(mdir):
            note('no NanoTrack models for the Nano Tracker; --get-models gets them')

    step('6. Summary')
    res = probe(py, 'off' if args.no_detector else 'on')
    _, blocking = summary(res, tools, args, mdir)
    for p in problems:
        note(f'problem: {p}')
    for p in blocking:
        note(f'BLOCKING: {p}')
    if blocking:
        raise SystemExit(1)
    if args.check_only:
        return 0

    step('7. Start the viewer')
    roots = roots_from(args)
    if not roots:
        note('no folder given: the viewer shows the folders opened last time, or the page asks you to choose one')
    if not port_free(host, args.port):
        bg = background_viewer(args.state_dir)
        if bg:
            raise SystemExit(f'port {args.port} on {host} is in use by the background viewer that ./viewer.sh start '
                             f'launched (PID {bg}). Stop it with ./viewer.sh stop (or restart it with '
                             f'./viewer.sh restart), or pick another port with --port.')
        raise SystemExit(f'port {args.port} on {host} is in use: another viewer may be running. Pick another with '
                         f'--port, or stop the other one.')
    if host not in ('127.0.0.1', 'localhost', '::1'):
        note(f'warning: --host {host} serves the viewer to every computer that can reach this one. '
             f'The viewer has no login.')
    cmd = [str(py), str(REPO / 'af_viewer.py'), *roots, '--host', host, '--port', str(args.port),
           '--box-backend', 'auto', '--det-mode', 'fast']
    if args.no_detector:                    # otherwise the viewer decides itself, so R52_DETECTOR still applies
        cmd += ['--detector', 'off']
    if args.state_dir:
        cmd += ['--state-dir', args.state_dir]
    cmd += passthrough
    if args.command_file:                   # viewer.sh start: it runs the command in the background itself
        Path(args.command_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.command_file).write_text('\0'.join(cmd) + '\0')
        note(f'command written to {args.command_file}')
        return 0
    note('$ ' + ' '.join(cmd))
    sys.stdout.flush()
    if WINDOWS:                             # os.exec* on Windows detaches the console; wait for the child instead
        try:
            return subprocess.call(cmd, cwd=REPO)
        except KeyboardInterrupt:
            return 130
    os.chdir(REPO)
    os.execv(cmd[0], cmd)


if __name__ == '__main__':
    sys.exit(main())
