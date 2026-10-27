#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Set up the Magpie viewer's backends and start it in its best mode, on Linux, macOS or Windows.

    python3 launch.py [ROOT ...] [options] [-- VIEWER_OPTIONS]

Each run goes through these steps. Every step can be repeated at no cost: done work is kept.

  1. Python environment. The launcher uses MAGPIE_PY when set. Otherwise it uses the first usable virtual
     environment of $MAGPIE_DATA/_venv_gpu, $MAGPIE_DATA/_venv_det, $MAGPIE_DATA/_venv_viewer and
     <repo>/.venv. With none of them it creates one: $MAGPIE_DATA/_venv_viewer when MAGPIE_DATA is set, else
     <repo>/.venv, with a base Python it finds itself (the launcher's own, the Windows "py" launcher, python.org
     installs, PATH; the Microsoft Store stub is skipped). The environment it owns (the one it creates) is repaired
     without a question: a moved or renamed folder is rewritten in place on Linux and macOS (then checked with
     "pip --version"); on Windows, and whenever the rewrite does not work, or the base Python is gone or of
     another minor version, or the environment is half made, it is recreated: the old folder is renamed aside,
     a new one is made and the requirements are installed, the old one is deleted on success and put back on
     failure. A missing pip is added with ensurepip. An environment that is not the launcher's own (a hand-made
     GPU one) is only rewritten in place, never replaced; when it stays broken the launcher makes its own.
     requirements-viewer.txt is installed once per change of the file (a stamp with its hash lives in the
     environment); a network failure of pip is tried once more; rawpy, onnxruntime and ncnn follow (one that has
     no wheel for this system is not tried again). The launcher never installs into a Python outside a virtual
     environment and never asks a question during the install.
  2. System tools. It checks libjpeg-turbo (required), exiftool (recommended), cmake and a C/C++
     compiler (for the compiled parts). A missing one is installed without a prompt when the system allows it
     (winget on Windows, brew on macOS, the package manager as root or with passwordless sudo on Linux;
     --no-system-install turns it off), else the install command is printed. On Windows it finds Visual
     Studio with vswhere, cmake in the Kitware or Visual Studio folders, and libjpeg-turbo and exiftool in
     their usual folders, and puts them on PATH for the run. Without cmake or a compiler nothing is built: the
     viewer then needs a libsharp that is already built (step 4), and the launcher stops when there is none.
  3. Compiled kernels. It builds field/native (libfocuskern, libboxkern) with cmake. The build runs
     incrementally, so an up-to-date build costs about a second. When the build folder's CMake cache
     was made for another path (the project folder was renamed or moved), the launcher cleans that
     build folder first, and does the same once if configuring fails with that error. --clean-build
     forces the clean for both build folders (step 4 too); only a folder with a CMakeCache.txt is removed.
  4. C++ sharpness library (required). It builds sharplib (libsharp) in MAGPIE_SHARPLIB, or in the sibling
     checkout ../sharplib. A missing sibling checkout is cloned first (remote: MAGPIE_SHARPLIB_GIT). The viewer has no
     Python or numpy fallback for it: a missing checkout, a failed build, MAGPIE_SHARPLIB=0 or a library that is
     not ABI 4 stops the launcher (exit 13) with the commands that fix it.
     It also builds crxfast (the CR3 metadata reader and fast CR3 decoder, required) in the sibling checkout
     ../crxfast, or in the checkout MAGPIE_CANON_CRXFAST names. A missing checkout is cloned (remote:
     MAGPIE_CRXFAST_GIT); a missing checkout, a failed build or MAGPIE_CANON_CRXFAST=0 stops the launcher (exit 13)
     with the commands that fix it. Both libraries fetch imgcore with CMake FetchContent: MAGPIE_IMGCORE (a folder)
     or ../imgcore replaces the download, and after the first fetch the configure runs offline. When that imgcore checkout
     is there, it also builds the imgcore facade (optional, <imgcore>/facade/build): one library over both that the viewer
     loads for its single-call reads (field/facade.py).
     MAGPIE_CANON_CRXFAST naming a library file is used as it is.
  5. Subject detector. It checks for the model files in the models folder (MAGPIE_MODELS, else
     $MAGPIE_DATA/_models, else <repo>/models) and opens a session the way the viewer does.
     When no model is there, it offers to get one (asked on a terminal; --get-models says yes).
     Getting the models downloads the YOLO11 weights and exports the ONNX and ncnn files. The
     export tools (ultralytics and CPU torch, about 1-2 GB) go into their own environment,
     $MAGPIE_DATA/_venv_yolo_export or <repo>/.venv-yolo-export, so the viewer's environment stays small.
  6. It prints a summary of the backends the viewer will use, including crxfast (CR3 metadata and decoder) and rawpy.
  7. It starts af_viewer.py in the foreground with --det-mode fast.
     Ctrl-C stops it.

Roots: the folders given on the command line, else MAGPIE_ROOTS (separated by os.pathsep:
':' on Linux and macOS, ';' on Windows), else MAGPIE_RAWS. With none of them, the viewer browses your home
folder and the folders you opened recently; its "Open folder..." button picks another one with the file
manager.

On Linux and macOS, ./viewer.sh start runs the same setup and then keeps the viewer running in the
background, with a log and a PID file (./viewer.sh stop, status, log).

Options after "--" go to af_viewer.py and win over the launcher's own choices, for example:
    python3 launch.py /data/cr3 -- --det-mode exact -j 8

For an installer: python launch.py --setup-only does all of the above without a prompt and without starting the
viewer. The exit code is 0 when set up, else one code per class (10 no usable Python, 11 virtual environment,
12 packages, 13 backend, 14 system tools, 15 probe, 17 port in use, 2 command line, 70 internal error). The last
line printed is "MAGPIE-LAUNCHER: OK ..." or "MAGPIE-LAUNCHER: FAILED (exit N, class): reason".
--check-only changes nothing and reports the state with the same exit codes.

The launcher uses only the Python standard library, so any Python 3.9 or newer can run it.
The virtual environment it creates needs Python 3.11 or newer (3.14 is the tested version).
"""

import argparse
import glob
import hashlib
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parent
WINDOWS = os.name == 'nt'
SHARPLIB_URL = 'https://github.com/magpie-image-viewer/sharplib.git'
CRXFAST_URL = 'https://github.com/magpie-image-viewer/crxfast.git'
FETCH_ERRORS = ('Failed to clone', 'HASH mismatch', 'Could not resolve host', 'fatal: unable to access')  # FetchContent
DET_MODELS = ('yolo11m-seg.onnx', 'yolo11m_dyn640.onnx', 'yolo11m.onnx', 'yolo11n.onnx', 'yolo11s.onnx')
SEG_MODELS = (
    'yolo11m-seg.onnx',
    'yolo11m_dyn640.onnx',
    'yolo11m.onnx',
)  # the models that give a subject mask (yolo11n/s are box-only)
EXPORT_PT = 'yolo11m-seg.pt'
MIN_PY = (3, 11)
PREFER_PY = ((3, 14), (3, 13), (3, 12), (3, 11))  # the tested version first
STAMP = '.magpie-stamp.json'  # in the virtual environment: what the launcher installed there
CMAKE = 'cmake'  # the cmake to run; find_cmake() may set a full path (Windows)
GEN_ARGS = []  # extra cmake configure arguments (a generator on Windows)
BUILD_ENV = None  # environment for the cmake subprocesses (Windows: the Visual Studio one); None: os.environ

# Exit codes. 0 = set up (the last line says OK); a failure has one code per class and one last line
# "MAGPIE-LAUNCHER: FAILED (exit N, class): reason" that an installer can read.
(
    EXIT_OK,
    EXIT_USAGE,
    EXIT_PYTHON,
    EXIT_VENV,
    EXIT_PACKAGES,
    EXIT_NATIVE,
    EXIT_TOOLS,
    EXIT_PROBE,
    EXIT_PORT,
    EXIT_INTERNAL,
) = 0, 2, 10, 11, 12, 13, 14, 15, 17, 70
EXIT_CLASS = {
    EXIT_USAGE: 'usage',
    EXIT_PYTHON: 'python',
    EXIT_VENV: 'virtual-environment',
    EXIT_PACKAGES: 'packages',
    EXIT_NATIVE: 'backend',
    EXIT_TOOLS: 'system-tools',
    EXIT_PROBE: 'probe',
    EXIT_PORT: 'port',
    EXIT_INTERNAL: 'internal',
}


class Fail(Exception):
    """a setup failure that stops the launcher: exit code (EXIT_*) and one readable message"""

    def __init__(self, code, msg):
        super().__init__(msg)
        self.code, self.msg = code, msg


# ---- output ----


def say(msg=''):
    print(msg, flush=True)


def step(title):
    say(f'\n== {title}')


def note(msg):
    say(f'   {msg}')


def _console_safe():
    """a Windows console or a pipe with a legacy code page must not crash on a non-ASCII folder name"""
    for f in (sys.stdout, sys.stderr):
        try:
            f.reconfigure(errors='replace')
        except (AttributeError, ValueError, OSError):
            pass


def run(cmd, cwd=None, env=None, quiet=False, timeout=None):
    """run cmd; -> exit code (124 after the timeout). quiet keeps stdout off the screen unless the command fails.
    The child never reads stdin: a closed or missing stdin must not stop an unattended run."""
    note('$ ' + ' '.join(str(c) for c in cmd))
    args = [str(c) for c in cmd]
    try:
        if not quiet:
            return subprocess.call(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, timeout=timeout)
        e = dict(os.environ if env is None else env, PYTHONIOENCODING='utf-8')
        p = subprocess.run(
            args,
            cwd=cwd,
            env=e,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        run.out = f'timed out after {timeout} s'
        note(run.out)
        return 124
    except OSError as e:
        run.out = f'could not start {args[0]}: {e}'
        note(run.out)
        return 127
    run.out = p.stdout  # output of the last quiet run
    if p.returncode:
        say(p.stdout[-4000:])
    return p.returncode


run.out = ''


def capture(cmd, timeout=60):
    """-> stdout of cmd (stdin closed), or None when it cannot run, times out or exits non-zero"""
    try:
        p = subprocess.run(
            [str(c) for c in cmd],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def longpath(p):
    """a path that Windows accepts beyond 260 characters (the \\\\?\\ form); other systems: unchanged"""
    p = os.path.abspath(str(p))
    if not WINDOWS or p.startswith('\\\\?\\'):
        return p
    return '\\\\?\\UNC\\' + p[2:] if p.startswith('\\\\') else '\\\\?\\' + p


def rmtree(p):
    """remove a folder tree, read-only files and long paths included; -> True when it is gone"""

    def onerr(func, path, *_):
        try:
            os.chmod(path, 0o700)
            func(path)
        except OSError:
            pass

    if os.path.islink(str(p)):
        try:
            os.unlink(str(p))
        except OSError:
            pass
    elif sys.version_info >= (3, 12):
        shutil.rmtree(longpath(p), onexc=onerr)
    else:
        shutil.rmtree(longpath(p), onerror=onerr)
    return not os.path.lexists(str(p))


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
    for key, pm in (
        ('arch', 'pacman'),
        ('debian', 'apt'),
        ('ubuntu', 'apt'),
        ('fedora', 'dnf'),
        ('rhel', 'dnf'),
        ('suse', 'zypper'),
    ):
        if key in ids:
            return pm
    for pm in ('pacman', 'apt', 'dnf', 'zypper'):
        if shutil.which(pm if pm != 'apt' else 'apt-get'):
            return pm
    return ''


# package names per tool and package manager
PACKAGES = {
    'turbojpeg': dict(
        pacman='libjpeg-turbo',
        apt='libturbojpeg0-dev',
        dnf='turbojpeg-devel',
        zypper='libturbojpeg0',
        brew='jpeg-turbo',
        winget='libjpeg-turbo.libjpeg-turbo.VC',
    ),
    'exiftool': dict(
        pacman='perl-image-exiftool',
        apt='libimage-exiftool-perl',
        dnf='perl-Image-ExifTool',
        zypper='exiftool',
        brew='exiftool',
        winget='OliverBetz.ExifTool',
    ),
    'cmake': dict(pacman='cmake', apt='cmake', dnf='cmake', zypper='cmake', brew='cmake', winget='Kitware.CMake'),
    'compiler': dict(
        pacman='base-devel',
        apt='build-essential',
        dnf='gcc gcc-c++ make',
        zypper='gcc gcc-c++ make',
        brew='(run: xcode-select --install)',
        winget='Microsoft.VisualStudio.2022.BuildTools (with the "Desktop development with C++" workload)',
    ),
    'venv': dict(apt='python3-venv'),
    'git': dict(pacman='git', apt='git', dnf='git', zypper='git', brew='git', winget='Git.Git'),
    'ninja': dict(winget='Ninja-build.Ninja'),
}
INSTALL_CMD = dict(
    pacman='sudo pacman -S --needed {}',
    apt='sudo apt install {}',
    dnf='sudo dnf install {}',
    zypper='sudo zypper install {}',
    brew='brew install {}',
    winget='winget install {}',
)


def install_hint(tool):
    pm = package_manager()
    pkg = PACKAGES.get(tool, {}).get(pm)
    if not pkg:
        return f'install {tool} with your system package manager'
    if pkg.startswith('('):
        return pkg[1:-1]
    return INSTALL_CMD[pm].format(pkg)


def vswhere():
    """-> path of vswhere.exe (Windows, installed with Visual Studio and the Build Tools) or None"""
    for var in ('ProgramFiles(x86)', 'ProgramFiles'):
        base = os.environ.get(var)
        if base:
            p = Path(base, 'Microsoft Visual Studio', 'Installer', 'vswhere.exe')
            if p.exists():
                return p
    return None


def find_vs():
    """-> installation folder of the newest Visual Studio (or Build Tools) with the C++ tools, or None (Windows only).
    vswhere runs once; the answer is kept."""
    if 'vs' in _VS_CACHE:
        return _VS_CACHE['vs']
    vw = vswhere() if WINDOWS else None
    out = None
    if vw is not None:
        out = capture(
            [
                vw,
                '-latest',
                '-products',
                '*',
                '-requires',
                'Microsoft.VisualStudio.Component.VC.Tools.x86.x64',
                '-property',
                'installationPath',
                '-utf8',
            ]
        )
    lines = (out or '').strip().splitlines()
    _VS_CACHE['vs'] = lines[0].strip() if lines else None
    return _VS_CACHE['vs']


def find_cmake():
    """-> the cmake to run: on PATH, else (Windows) the Kitware install or the one Visual Studio bundles; None when missing"""
    global CMAKE
    found = shutil.which('cmake')
    if not found and WINDOWS:
        cands = [
            Path(os.environ.get(v, ''), 'CMake', 'bin', 'cmake.exe')
            for v in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA')
            if os.environ.get(v)
        ]
        vs = find_vs()
        if vs:
            cands.append(
                Path(vs, 'Common7', 'IDE', 'CommonExtensions', 'Microsoft', 'CMake', 'CMake', 'bin', 'cmake.exe')
            )
        found = next((str(c) for c in cands if c.exists()), None)
    if found:
        CMAKE = found
    return found


def find_ninja():
    """-> path to a working ninja binary, or None. Verifies execution. Windows also looks in WinGet's links folder,
    Program Files and the Ninja that Visual Studio bundles with its CMake component."""
    exe = shutil.which('ninja')
    if exe and capture([exe, '--version']):
        return exe
    if not WINDOWS:
        return None

    local = os.environ.get('LOCALAPPDATA', '')
    cands = []
    if local:
        cands.append(Path(local, 'Microsoft', 'WinGet', 'Links', 'ninja.exe'))
    for var in ('ProgramFiles', 'ProgramFiles(x86)'):
        base = os.environ.get(var)
        if base:
            cands.append(Path(base, 'Ninja', 'ninja.exe'))
    vs = find_vs()
    if vs:
        cands.append(Path(vs, 'Common7', 'IDE', 'CommonExtensions', 'Microsoft', 'CMake', 'Ninja', 'ninja.exe'))

    for c in cands:
        if c.is_file() and capture([str(c), '--version']):
            add_to_path(c.parent)
            return str(c)
    return None


def host_arch():
    """-> the Visual Studio target name for the machine this Python runs on: 'x64', 'arm64' or 'x86'"""
    m = platform.machine().lower()
    if m in ('arm64', 'aarch64'):
        return 'arm64'
    if m in ('amd64', 'x86_64', 'x64'):
        return 'x64'
    return 'x86'


def vcvars_command(vs, arch):
    """-> the command line that sets up the Visual Studio environment for arch: vcvarsall.bat with the architecture,
    else the single-architecture script (vcvars64.bat, vcvarsarm64.bat); None when neither exists. Pure apart from the
    file checks, so it can be tested with a fake folder."""
    build = Path(vs, 'VC', 'Auxiliary', 'Build')
    allbat = build / 'vcvarsall.bat'
    if allbat.is_file():
        return f'call "{allbat}" {arch}'
    one = build / {'x64': 'vcvars64.bat', 'arm64': 'vcvarsarm64.bat', 'x86': 'vcvars32.bat'}.get(arch, 'vcvars64.bat')
    if one.is_file():
        return f'call "{one}"'
    return None


def parse_env_set(text):
    """-> dict of the NAME=value lines of the output of the cmd.exe command "set". Lines without a name or without '='
    (the hidden =C: entries, a continued value, an error message) are skipped."""
    env = {}
    for line in text.splitlines():
        k, eq, v = line.partition('=')
        if eq and k and not k.startswith('='):
            env[k] = v
    return env


def cl_fits_arch(env, arch):
    """True when the environment (a mapping) carries a Visual Studio setup that targets arch (VSCMD_ARG_TGT_ARCH)"""
    return env.get('VSCMD_ARG_TGT_ARCH', '').strip().lower() == arch


MSVC_ENV = {}  # setup_msvc_env() answer kept for the run, under the key 'env'
_VS_CACHE = {}  # find_vs() answer kept for the run


def setup_msvc_env():
    """Windows: -> the environment (a dict) that makes cl and the Windows SDK usable, None when os.environ already
    does (a Developer Command Prompt that targets this machine's architecture), or {} when it cannot be made (a note
    says why). The answer, a failure too, is kept for the run, so the vcvars call (up to 90 s) is not repeated for each
    build. The caller passes the dict as env= to the cmake subprocesses only; os.environ stays unchanged.
    Decoding: the command runs "chcp 65001" first, so cmd.exe prints "set" in UTF-8 on any Windows language; the bytes
    are decoded as UTF-8 with errors='replace'. The OEM code page would need a lookup and differs per console."""
    if 'env' in MSVC_ENV:
        return MSVC_ENV['env']
    MSVC_ENV['env'] = {}
    if not WINDOWS:
        return MSVC_ENV['env']
    arch = host_arch()
    if shutil.which('cl') and cl_fits_arch(os.environ, arch):
        MSVC_ENV['env'] = None  # a matching Developer Command Prompt: nothing to import
        return None
    vs = find_vs()
    vc = vcvars_command(vs, arch) if vs else None
    if not vc:
        note(f'Visual Studio environment: no vcvars script for {arch} found, so the Visual Studio generator is used')
        return MSVC_ENV['env']
    try:
        # one string, so CreateProcessW does not escape the quotes
        p = subprocess.run(
            f'cmd.exe /s /c "chcp 65001>nul && {vc} && set"',
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=90,
        )
    except subprocess.TimeoutExpired:
        note('Visual Studio environment: vcvars did not finish within 90 s, so the Visual Studio generator is used')
        return MSVC_ENV['env']
    except OSError as e:
        note(f'Visual Studio environment: could not run cmd.exe ({e}), so the Visual Studio generator is used')
        return MSVC_ENV['env']
    env = parse_env_set(p.stdout.decode('utf-8', errors='replace'))
    if p.returncode != 0 or not env:
        err = p.stderr.decode('utf-8', errors='replace').strip()[-300:]
        note(
            f'Visual Studio environment: vcvars failed (exit {p.returncode}); the Visual Studio generator is used. {err}'
        )
        return MSVC_ENV['env']
    MSVC_ENV['env'] = env
    return env


def has_compiler():
    """a compiler cmake can use. Windows: Visual Studio with the C++ tools (found with vswhere), else MinGW or clang with a generator.
    The Visual Studio environment itself is set up later, when a build starts (prepare_toolchain)."""
    global GEN_ARGS
    GEN_ARGS = []
    if WINDOWS:
        ninja = find_ninja()
        if find_vs():
            return True
        if shutil.which('gcc') or shutil.which('clang'):
            if ninja:
                GEN_ARGS = ['-G', 'Ninja']
                return True
            if shutil.which('mingw32-make'):
                GEN_ARGS = ['-G', 'MinGW Makefiles']
                return True
        return False
    return bool(shutil.which('cc') or shutil.which('gcc') or shutil.which('clang'))


def prepare_toolchain():
    """call before a build. On Windows with Visual Studio and Ninja this sets GEN_ARGS to Ninja with cl named as the
    compiler (a MinGW gcc on PATH must not win) and BUILD_ENV to the vcvars environment. Without Ninja, or when vcvars
    fails, GEN_ARGS stays empty (the Visual Studio generator) and BUILD_ENV None. Other systems: nothing changes."""
    global GEN_ARGS, BUILD_ENV
    BUILD_ENV = None
    if not WINDOWS or not find_vs():
        return
    GEN_ARGS = []
    if not find_ninja():
        return
    env = setup_msvc_env()
    if env == {}:
        return
    GEN_ARGS = ['-G', 'Ninja', '-DCMAKE_C_COMPILER=cl', '-DCMAKE_CXX_COMPILER=cl']
    BUILD_ENV = env


def add_to_path(folder):
    """put folder on PATH for this run; the probe and the viewer inherit it"""
    if folder and os.path.normcase(str(folder)) not in [
        os.path.normcase(x) for x in os.environ.get('PATH', '').split(os.pathsep)
    ]:
        os.environ['PATH'] = str(folder) + os.pathsep + os.environ.get('PATH', '')


def find_windows_tool(name, dirs):
    """search well-known Windows folders (and WinGet's package folder) for a file; put its folder on PATH; -> True when found"""
    if any(os.path.isfile(os.path.join(d, name)) for d in os.environ.get('PATH', '').split(os.pathsep) if d):
        return True
    local = os.environ.get('LOCALAPPDATA', '')
    pf = [os.environ.get(v, '') for v in ('ProgramFiles', 'ProgramFiles(x86)')]
    cands = list(dirs)
    cands += [str(Path(x, d)) for x in pf if x for d in ('libjpeg-turbo64/bin', 'ExifTool', 'exiftool')]
    if local:
        cands += [str(Path(local, 'Microsoft', 'WinGet', 'Links')), str(Path(local, 'Programs', 'ExifTool'))]
        cands += glob.glob(str(Path(local, 'Microsoft', 'WinGet', 'Packages', '*')) + '/**/' + name, recursive=True)
    for c in cands:
        f = Path(c) if Path(c).name.lower() == name.lower() else Path(c, name)
        if f.is_file():
            add_to_path(f.parent)
            return True
    return False


def have_turbojpeg():
    """True when the libjpeg-turbo library loads the way field/tjdec.py loads it (ctypes)"""
    import ctypes
    import ctypes.util

    for name in (
        'libturbojpeg.so.0',
        'libturbojpeg.0.dylib',
        'libturbojpeg.dylib',
        ctypes.util.find_library('turbojpeg') or '',
    ):
        if name:
            try:
                ctypes.CDLL(name)
                return True
            except OSError:
                pass
    return False


def can_system_install():
    """-> the command prefix for installing system packages without a prompt ([] when allowed as is, or ['sudo', '-n']), else None"""
    if WINDOWS:
        return None
    if sys.platform == 'darwin':
        return []
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        return []
    if (
        shutil.which('sudo')
        and subprocess.call(
            ['sudo', '-n', 'true'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        == 0
    ):
        return ['sudo', '-n']
    return None


def system_install(tool, args):
    """try to install a system tool without any prompt (winget on Windows, brew on macOS, the package manager as root or
    with passwordless sudo on Linux); -> True when the command succeeded. False leaves the caller to print the hint."""
    if getattr(args, 'no_system_install', False):
        return False
    pm = package_manager()
    pkg = PACKAGES.get(tool, {}).get(pm)
    if not pkg or pkg.startswith('(') or ' (' in pkg:
        return False
    env = dict(os.environ, DEBIAN_FRONTEND='noninteractive', HOMEBREW_NO_AUTO_UPDATE='1')
    if pm == 'winget':
        if not shutil.which('winget'):
            return False
        cmd = [
            'winget',
            'install',
            '--id',
            pkg,
            '-e',
            '--silent',
            '--accept-package-agreements',
            '--accept-source-agreements',
            '--disable-interactivity',
        ]
    else:
        prefix = can_system_install()
        if prefix is None:
            return False
        verbs = dict(
            pacman=['pacman', '-S', '--needed', '--noconfirm'],
            apt=['apt-get', 'install', '-y'],
            dnf=['dnf', 'install', '-y'],
            zypper=['zypper', '-n', 'install'],
            brew=['brew', 'install'],
        )
        if pm not in verbs:
            return False
        cmd = (prefix if pm != 'brew' else []) + verbs[pm] + pkg.split()
    note(f'installing {tool} with {pm} (no prompt)')
    return run(cmd, env=env, quiet=True, timeout=1800) == 0


# ---- step 1: the Python environment ----


def venv_python(venv):
    return Path(venv, 'Scripts', 'python.exe') if WINDOWS else Path(venv, 'bin', 'python')


def data_dir():
    v = (os.environ.get('MAGPIE_DATA') or '').strip()
    return Path(v).expanduser() if v else None


def in_venv(py):
    """True when interpreter py runs inside a virtual environment"""
    out = capture([py, '-c', 'import sys; print(sys.prefix != sys.base_prefix)'])
    return (out or '').strip() == 'True'


def py_version(py):
    out = capture([py, '-c', 'import sys; print(*sys.version_info[:3])'])
    try:
        v = tuple(int(x) for x in (out or '').split())
    except ValueError:
        return None
    return v if len(v) == 3 else None


def venv_of(py):
    """the virtual environment folder of its interpreter <venv>/bin/python or <venv>/Scripts/python.exe"""
    return Path(py).parent.parent


def _bin_dir(venv):
    return Path(venv, 'Scripts' if WINDOWS else 'bin')


def _text_files(venv):
    """-> [(file, text)] of the small text files in the venv's bin/Scripts folder (binaries and symlinks skipped)"""
    out = []
    for f in sorted(_bin_dir(venv).iterdir()):
        try:
            if f.is_file() and not f.is_symlink() and f.stat().st_size <= 1 << 20:
                raw = f.read_bytes()
                if b'\0' not in raw[:8192]:
                    out.append((f, raw.decode('utf-8')))
        except (OSError, UnicodeDecodeError):
            pass
    return out


def venv_old_paths(venv, files):
    """-> other folders this virtual environment was made in (moved or renamed folders), from its activate scripts and the
    shebang lines of its bin scripts. A shebang counts only when it names <folder>/bin/python* with the venv's folder name."""
    venv = Path(os.path.abspath(venv))
    olds = []
    for f, text in files:
        if f.name in ('activate', 'activate.bat'):
            m = re.search(r'^\s*(?:export |set "?)?VIRTUAL_ENV=(?:\$\(cygpath )?["\']?([^"\')\r\n$]+)', text, re.M)
            olds += [m.group(1).strip()] if m else []
        else:
            m = re.match(r'#!\s*(.+?)[\\/](?:bin|Scripts)[\\/]python[\w.]*', text)
            if m and os.path.basename(m.group(1)) == venv.name:
                olds.append(m.group(1))
    return [
        o
        for o in dict.fromkeys(olds)
        if os.path.normcase(os.path.abspath(o)) != os.path.normcase(str(venv)) and not _same_path(o, venv)
    ]


def read_cfg(venv):
    """-> pyvenv.cfg of a virtual environment as a dict, or None when it is missing"""
    try:
        text = Path(venv, 'pyvenv.cfg').read_text(errors='replace')
    except OSError:
        return None
    cfg = {}
    for line in text.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            cfg[k.strip()] = v.strip()
    return cfg


def read_stamp(venv):
    try:
        d = json.loads(Path(venv, STAMP).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_stamp(venv, **kw):
    """record what the launcher did in the virtual environment (the folder it was made in, the hash of the requirements)"""
    d = read_stamp(venv)
    d.update(kw, path=os.path.abspath(venv))
    try:
        Path(venv, STAMP).write_text(json.dumps(d, indent=1))
    except OSError:
        pass


def reqs_hash():
    h = hashlib.sha256()
    for n in ('requirements-viewer.txt', 'requirements-research.txt'):
        try:
            h.update((REPO / n).read_bytes())
        except OSError:
            pass
    return h.hexdigest()[:16]


def pip_ok(py):
    return capture([py, '-m', 'pip', '--version']) is not None


def venv_problem(venv, fix=True):
    """-> why the virtual environment cannot be used (a string), or None when it works. With fix, a missing pip is added."""
    py = venv_python(venv)
    if not os.path.lexists(py):
        return 'its interpreter is missing (a half-created environment)'
    cfg = read_cfg(venv)
    if cfg is None:
        return 'pyvenv.cfg is missing'
    home = cfg.get('home')
    if home and not os.path.isdir(home):
        return f'its base Python folder {home} is gone (Python upgraded or uninstalled)'
    if not py.exists():
        return 'its interpreter link points to a Python that is gone'
    ver = py_version(py)
    if ver is None:
        return 'its interpreter does not run (the base Python is gone or broken)'
    if ver[:2] < MIN_PY:
        return f'it uses Python {ver[0]}.{ver[1]}, and the viewer needs {MIN_PY[0]}.{MIN_PY[1]} or newer'
    m = re.match(r'(\d+)\.(\d+)', cfg.get('version_info') or cfg.get('version') or '')
    if m and (int(m.group(1)), int(m.group(2))) != ver[:2]:
        return (
            f'it was made for Python {m.group(1)}.{m.group(2)} and its base Python is now {ver[0]}.{ver[1]}: '
            f'the installed packages do not fit'
        )
    if not pip_ok(py):
        if fix:
            note('pip is missing in the virtual environment; adding it with ensurepip')
            run([py, '-m', 'ensurepip', '--upgrade', '--default-pip'], quiet=True, timeout=600)
        if not pip_ok(py):
            return 'pip is missing and ensurepip could not add it'
    return None


def moved_from(venv):
    """-> the other folders this virtual environment was made in (it was moved or renamed), else []"""
    try:
        olds = venv_old_paths(venv, _text_files(venv))
    except OSError:
        olds = []
    old = read_stamp(venv).get('path')
    if old and not _same_path(old, venv) and old not in olds:
        olds.append(old)
    return olds


def repair_venv(venv, olds):
    """A virtual environment that was moved or renamed keeps its old folder in bin/ scripts (shebang lines), the activate
    scripts and pyvenv.cfg, so pip and the console scripts fail. Rewrite each old folder to the new one, in place; the
    installed packages stay. Linux and macOS only: on Windows the Scripts/*.exe launchers embed the path (binary), so
    prepare_venv recreates the environment there."""
    venv = Path(os.path.abspath(venv))
    files = _text_files(venv)
    cfg = venv / 'pyvenv.cfg'
    try:
        files.append((cfg, cfg.read_text()))
    except OSError:
        pass
    fixed = []
    for f, text in files:
        if f.name.startswith(('activate', 'Activate')) or f.name == 'pyvenv.cfg':
            new = text
            for o in olds:
                new = new.replace(o, str(venv))
        else:  # a console script: only its shebang (first 3 lines) names the interpreter
            lines = text.splitlines(keepends=True)
            head = ''.join(lines[:3])
            for o in olds:
                head = head.replace(o, str(venv))
            new = head + ''.join(lines[3:])
        if new != text:
            try:
                mode = f.stat().st_mode
                f.write_text(new, encoding='utf-8')
                f.chmod(mode)
                fixed.append(f.name)
            except OSError as e:
                note(f'could not rewrite {f}: {e}')
    note(
        f'the virtual environment {venv} was made in {", ".join(olds)}; rewrote the old folder in {len(fixed)} files '
        f'({", ".join(fixed) or "none"}). The installed packages are kept.'
    )
    stale = []
    for f in venv.glob('lib*/python*/site-packages/**/*'):
        if f.name == 'direct_url.json' or f.suffix == '.pth':
            try:
                if any(o in f.read_text(errors='replace') for o in olds):
                    stale.append(str(f.relative_to(venv)))
            except OSError:
                pass
    if stale:
        note(f'these packages still name the old folder: {", ".join(stale[:10])}')
    write_stamp(venv)


def prepare_venv(v, get_base, modify, may_recreate):
    """make the virtual environment v usable; -> its python, or None when it cannot be used and may not be recreated.
    modify False (--no-install, --check-only) reports a problem and changes nothing. Only an environment the launcher
    owns (may_recreate) is replaced; another one is repaired in place at most."""
    reason = venv_problem(v, fix=modify)
    if not reason:
        olds = moved_from(v)
        if olds:
            if WINDOWS:
                reason = (
                    f'its folder was moved or renamed (it was made in {olds[0]}), '
                    f'and its Scripts\\*.exe launchers name the old folder'
                )
            elif modify:
                repair_venv(v, olds)
                reason = venv_problem(v)  # verify with pip --version; a rewrite that did not work means recreate
                if reason:
                    note(f'the path rewrite did not repair it: {reason}')
            else:
                note(
                    f'the virtual environment {v} was made in {olds[0]}; it is repaired when the launcher may modify it'
                )
    if not reason:
        return venv_python(v)
    if not (modify and may_recreate):
        note(
            f'the virtual environment {v} is not usable: {reason}'
            + ('' if modify else ' (nothing is changed)')
            + ('' if may_recreate else '; it is left alone, the launcher makes its own environment instead')
        )
        return None
    recreate_venv(v, get_base(), reason)
    return venv_python(v)


def create_venv(venv, base, args=None):
    """python -m venv, with pip; -> True when the new environment runs and has pip"""
    if run([base, '-m', 'venv', venv], quiet=True, timeout=600) != 0:
        if 'ensurepip' in run.out and system_install('venv', args or argparse.Namespace()):
            shutil.rmtree(longpath(venv), ignore_errors=True)
            run([base, '-m', 'venv', venv], quiet=True, timeout=600)
    py = venv_python(venv)
    if not py.exists():
        return False
    if not pip_ok(py):
        run([py, '-m', 'ensurepip', '--upgrade', '--default-pip'], quiet=True, timeout=600)
    return pip_ok(py)


def recreate_venv(venv, base, reason, args=None):
    """Replace a broken virtual environment: rename it aside, make a new one, install the requirements, delete the old one.
    On a failure the old one is put back. Raises Fail(EXIT_VENV) when nothing works."""
    venv = Path(os.path.abspath(venv))
    note(f'recreating the virtual environment {venv}: {reason}')
    old = None
    if os.path.lexists(venv):
        old = venv.with_name(f'{venv.name}.old-{time.strftime("%Y%m%d-%H%M%S")}')
        try:
            os.rename(longpath(venv), longpath(old))
        except OSError as e:
            raise Fail(
                EXIT_VENV,
                f'cannot move the old virtual environment {venv} aside ({e}); stop programs that use '
                f'it (a running viewer, or a shell that has it active) and run the launcher again',
            )
        note(f'the old environment is kept as {old} until the new one works')
    ok = create_venv(venv, base, args) and install_requirements(venv_python(venv), upgrade_pip=True)
    if not ok:
        rmtree(venv)
        if old:
            try:
                os.rename(longpath(old), longpath(venv))
                note(f'the old environment is put back in {venv}')
            except OSError as e:
                note(f'could not put the old environment back: {e}; it is in {old}')
        raise Fail(
            EXIT_VENV, f'could not create a working virtual environment in {venv} with {base} (see the output above)'
        )
    write_stamp(venv)
    if old and not rmtree(old):
        note(f'could not delete {old} (a file is in use); delete it by hand later, or the launcher leaves it')
    for leftover in venv.parent.glob(venv.name + '.old-*'):
        if leftover != old and leftover.is_dir():
            rmtree(leftover)


def python_info(exe):
    """-> (major, minor, micro, is64) of a Python that has venv and ensurepip, else None"""
    out = capture(
        [exe, '-c', 'import sys, venv, ensurepip; print(*sys.version_info[:3], int(sys.maxsize > 2**32))'], timeout=30
    )
    try:
        v = [int(x) for x in (out or '').split()]
        return tuple(v) if len(v) == 4 else None
    except ValueError:
        return None


def python_candidates():
    """-> interpreters that may serve as the base Python of a new virtual environment, best guess first"""
    c = [getattr(sys, '_base_executable', None) or sys.executable, sys.executable]
    if WINDOWS:
        if shutil.which('py'):
            c += re.findall(r'([A-Za-z]:\\[^\r\n]*?python[\w.]*\.exe)', capture(['py', '-0p']) or '', re.I)
            one = capture(['py', '-3', '-c', 'import sys; print(sys.executable)'])
            c += [one.strip()] if one else []
        for var, sub in (('LOCALAPPDATA', ('Programs', 'Python')), ('ProgramFiles', ()), ('ProgramFiles(x86)', ())):
            base = os.environ.get(var)
            if base:
                c += sorted(glob.glob(str(Path(base, *sub, 'Python3*', 'python.exe'))), reverse=True)
        for d in os.environ.get('PATH', '').split(os.pathsep):
            if d and os.path.lexists(os.path.join(d, 'python.exe')):
                c.append(os.path.join(d, 'python.exe'))
    else:
        names = [f'python{a}.{b}' for a, b in PREFER_PY] + ['python3', 'python']
        c += [shutil.which(n) for n in names]
        c += [f'/opt/homebrew/bin/python{a}.{b}' for a, b in PREFER_PY] + [
            f'/usr/local/bin/python{a}.{b}' for a, b in PREFER_PY
        ]
    seen, out = set(), []
    for x in c:
        if x and os.path.lexists(x):
            k = os.path.normcase(os.path.abspath(x))
            if k not in seen:
                seen.add(k)
                out.append(x)
    return out


def is_store_stub(path):
    """the Microsoft Store 'python.exe' alias that only opens the Store when Python is not installed"""
    return WINDOWS and 'microsoft\\windowsapps' in str(path).lower().replace('/', '\\')


def find_base_python():
    """-> path of a Python to make virtual environments with (3.11 or newer, with venv and ensurepip, 64-bit on Windows).
    Raises Fail(EXIT_PYTHON) with one clear message when there is none."""
    best, rejected = None, []
    for exe in python_candidates():
        info = python_info(exe)
        if info is None:
            rejected.append(
                f'{exe}: '
                + (
                    'the Microsoft Store stub, not a Python'
                    if is_store_stub(exe)
                    else 'does not run, or has no venv/ensurepip module'
                )
            )
            continue
        if info[:2] < MIN_PY:
            rejected.append(f'{exe}: Python {info[0]}.{info[1]} is too old')
            continue
        if WINDOWS and not info[3]:
            rejected.append(f'{exe}: 32-bit Python (turbojpeg.dll is 64-bit)')
            continue
        rank = PREFER_PY.index(info[:2]) if info[:2] in PREFER_PY else len(PREFER_PY)
        if best is None or rank < best[0]:
            best = (rank, exe, info)
        if rank == 0:
            break
    if best is None:
        hint = (
            'install Python 3.14 (64-bit) from python.org or with: winget install Python.Python.3.14'
            if WINDOWS
            else f'install Python {MIN_PY[0]}.{MIN_PY[1]} or newer with its venv module ({install_hint("venv")}), '
            f'or set MAGPIE_PY to a Python of a virtual environment'
        )
        raise Fail(
            EXIT_PYTHON,
            f'no usable Python {MIN_PY[0]}.{MIN_PY[1]}+ found ({"; ".join(rejected) or "none installed"}); {hint}',
        )
    note(f'base Python for new virtual environments: {best[1]} ({best[2][0]}.{best[2][1]}.{best[2][2]})')
    return best[1]


def check_long_paths(venv):
    """Windows: warn when a long environment path can hit the 260-character limit and long paths are off"""
    if not WINDOWS or len(str(venv)) < 90:
        return
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\FileSystem') as k:
            if winreg.QueryValueEx(k, 'LongPathsEnabled')[0]:
                return
    except (ImportError, OSError):
        pass
    note(
        f'warning: the virtual environment path is long ({len(str(venv))} characters) and Windows long paths are off; '
        f'a package with deep folders may fail to install. Use --venv with a shorter folder, or turn on LongPathsEnabled.'
    )


def pick_python(args):
    """-> (python path, how it was chosen), creating or repairing a virtual environment as needed"""
    if os.environ.get('MAGPIE_PY'):
        return Path(os.environ['MAGPIE_PY']), 'MAGPIE_PY'
    data = data_dir()
    modify = not (args.no_install or args.check_only)
    cands = []
    if args.venv:
        cands.append(Path(args.venv).expanduser())
    else:
        if data:
            cands += [data / '_venv_gpu', data / '_venv_det', data / '_venv_viewer']
        cands.append(REPO / '.venv')
    target = cands[0] if args.venv else (data / '_venv_viewer' if data else REPO / '.venv')
    base = []

    def get_base():
        if not base:
            base.append(find_base_python())
        return base[0]

    for v in cands:
        if not os.path.lexists(v):
            continue
        is_venv = os.path.lexists(venv_python(v)) or os.path.exists(v / 'pyvenv.cfg')
        if v != target and not is_venv:
            continue  # not an environment: leave it alone
        if v == target and not is_venv and v.is_dir() and any(v.iterdir()):
            raise Fail(
                EXIT_VENV,
                f'{v} exists, is not empty and is not a virtual environment; the launcher will not '
                f'replace it. Choose another folder with --venv, or remove it.',
            )
        py = prepare_venv(v, get_base, modify, v == target)
        if py is not None:
            return py, f'existing virtual environment {v}'
    if args.no_install or args.check_only:
        return Path(
            sys.executable
        ), 'the launcher\'s own Python (--no-install or --check-only: no virtual environment created)'
    check_long_paths(target)
    note(f'creating a virtual environment in {target}')
    target.parent.mkdir(parents=True, exist_ok=True)
    if not create_venv(target, get_base(), args):
        rmtree(target)
        raise Fail(
            EXIT_VENV, f'could not create the virtual environment {target} with {get_base()} (see the output above)'
        )
    if not install_requirements(venv_python(target), upgrade_pip=True):
        raise Fail(
            EXIT_PACKAGES,
            f'pip could not install requirements-viewer.txt into {target} (no network? see the output above)',
        )
    write_stamp(target)
    return venv_python(target), f'new virtual environment {target}'


def importable(py, *mods):
    code = 'import importlib.util, sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in sys.argv[1:]) else 1)'
    return subprocess.call([str(py), '-c', code, *mods], stdin=subprocess.DEVNULL) == 0


NET_MARKERS = (
    'Connection',
    'timed out',
    'Temporary failure',
    'Could not fetch URL',
    'Max retries',
    'ProxyError',
    'SSLError',
    'getaddrinfo',
    'Network is unreachable',
    'Name or service not known',
    'ReadTimeout',
    'RemoteDisconnected',
    'Errno 11001',
)


def pip_install(py, *spec):
    """pip install without a prompt; a network failure is tried once more after 10 s. -> True on success"""
    cmd = [
        py,
        '-m',
        'pip',
        'install',
        '--disable-pip-version-check',
        '--no-input',
        '--retries',
        '3',
        '--timeout',
        '30',
        *spec,
    ]
    for attempt in (1, 2):
        if run(cmd, quiet=True, timeout=3600) == 0:
            return True
        if attempt == 1 and any(m in run.out for m in NET_MARKERS):
            note('pip hit a network problem; trying once more in 10 s')
            time.sleep(10)
            continue
        break
    return False


def pip_no_wheel():
    """the last pip failure was 'no such package or wheel here', not a network problem: a retry cannot help"""
    return 'No matching distribution' in run.out or 'Could not find a version' in run.out


def install_requirements(py, upgrade_pip=False):
    """pip install -r requirements-viewer.txt and record it in the environment's stamp; -> True on success"""
    if upgrade_pip and not pip_install(py, '--upgrade', 'pip'):
        note('pip could not upgrade itself; going on with the pip it has')
    note('installing requirements-viewer.txt')
    if not pip_install(py, '-r', REPO / 'requirements-viewer.txt'):
        return False
    v = py_version(py)
    try:
        Path(venv_of(py), STAMP).write_text(
            json.dumps(
                dict(reqs=reqs_hash(), py=f'{v[0]}.{v[1]}' if v else '', path=os.path.abspath(venv_of(py)), skip=[]),
                indent=1,
            )
        )
    except OSError:
        pass
    return True


def ensure_packages(py, args):
    """install what the viewer needs into py's virtual environment; -> list of problems. Raises Fail(EXIT_PACKAGES) when
    the requirements cannot be installed. A stamp in the environment holds the hash of the requirements, so a run with
    nothing new installs nothing."""
    problems = []
    venv_ok = in_venv(py)
    can_install = not (args.no_install or args.check_only) and venv_ok
    venv = venv_of(py)
    stamp = read_stamp(venv) if venv_ok else {}
    v = py_version(py)
    same = stamp.get('reqs') == reqs_hash() and stamp.get('py') == (f'{v[0]}.{v[1]}' if v else None)
    # matplotlib is in the requirements too, but only the report and plot code imports it
    core = importable(py, 'numpy', 'PIL', 'pandas')
    if not (same and core) and can_install:
        if not install_requirements(py):
            raise Fail(
                EXIT_PACKAGES,
                f'pip could not install requirements-viewer.txt into {venv} (no network? see the output above)',
            )
        stamp = read_stamp(venv)
    elif not core:
        problems.append(f'the viewer\'s packages are missing: {py} -m pip install -r requirements-viewer.txt')
    skip = set(stamp.get('skip') or [])

    def optional(mod, spec, why_on, on_fail, is_problem=False):
        if importable(py, mod):
            return
        if not can_install:
            note(f'{mod} is not installed: {on_fail}')
            return
        if mod in skip:
            note(f'{mod}: no package for this system (pip said so earlier): {on_fail}')
            return
        note(f'installing {spec} ({why_on})')
        if pip_install(py, spec):
            return
        if pip_no_wheel():
            skip.add(mod)
            write_stamp(venv, skip=sorted(skip))
        if is_problem:
            problems.append(f'pip could not install {spec}; {on_fail}')
        else:
            note(f'pip could not install {spec}: {on_fail}')

    optional(
        'rawpy',
        'rawpy',
        'RAW decode switch and Olympus ORF develop',
        'the RAW decode switch and the ORF RAW develop stay off, and ORF files use the embedded preview',
    )
    if args.no_detector:
        return problems
    optional('onnxruntime', 'onnxruntime', 'subject detector on the CPU', 'the subject detector stays off', True)
    optional(
        'ncnn',
        'ncnn',
        'subject detector on a Vulkan GPU, used only when a GPU is found',
        'the detector uses onnxruntime',
    )
    return problems


# ---- steps 3 and 4: the compiled parts ----


def _same_path(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def cache_values(build, keys):
    """-> dict of the first value of each name in keys (CMAKE_HOME_DIRECTORY, CMAKE_GENERATOR, ...) found in
    build/CMakeCache.txt; None when the file is missing or holds none of them"""
    try:
        text = (Path(build) / 'CMakeCache.txt').read_text(errors='replace')
    except OSError:
        return None
    vals = {}
    for line in text.splitlines():
        for k in keys:
            if line.startswith(k + ':') and k not in vals:
                vals[k] = line.split('=', 1)[1].strip()
    return vals or None


def cache_paths(build):
    """-> (CMAKE_HOME_DIRECTORY, CMAKE_CACHEFILE_DIR) from build/CMakeCache.txt, or None when it is missing or has neither"""
    vals = cache_values(build, ('CMAKE_HOME_DIRECTORY', 'CMAKE_CACHEFILE_DIR'))
    if vals is None:
        return None
    return vals.get('CMAKE_HOME_DIRECTORY'), vals.get('CMAKE_CACHEFILE_DIR')


def stale_cache(src, build):
    """-> the old path when build/CMakeCache.txt was made for another source or build folder (the project moved), else None"""
    paths = cache_paths(build)
    if paths is None:
        return None
    for old, now in zip(paths, (src, build)):
        if old and not _same_path(old, now):
            return old
    return None


def wanted_generator(gen_args):
    """-> the generator named in a cmake argument list ('-G', name), or None when it names none"""
    for i, a in enumerate(gen_args):
        if a == '-G' and i + 1 < len(gen_args):
            return gen_args[i + 1]
        if a.startswith('-G') and len(a) > 2:
            return a[2:]
    return None


def generator_switched(cached, gen_args, windows):
    """True when a build folder made with the generator cached cannot serve a configure with gen_args. Only Windows
    switches between Ninja, MinGW Makefiles and Visual Studio; elsewhere an existing cache is left to cmake. Without
    -G on Windows the Visual Studio generator is the default."""
    if not windows or not cached:
        return False
    want = wanted_generator(gen_args)
    if want is None:
        return not cached.startswith('Visual Studio')
    return cached != want


def clean_build_dir(build):
    """remove a CMake build folder; only one that holds a CMakeCache.txt. Read-only files and long paths are handled
    by rmtree(). -> True when the folder holds no CMakeCache.txt afterwards (also when there was none to remove)"""
    if cache_paths(build) is None:
        note(f'{build}: no CMake cache, nothing to clean')
        return True
    rmtree(build)
    if (Path(build) / 'CMakeCache.txt').exists():
        note(
            f'{build}: could not remove the old CMake build folder (a program may hold files in it); '
            f'close it, or delete the folder by hand'
        )
        return False
    return True


def cmake_build(src, build, defs, what, clean=False, imgcore=False):
    """configure and build src into build (Release); -> True when both steps succeed.
    A build folder made for another path (folder renamed or moved) or with another generator (Windows: Ninja and
    Visual Studio leave their libraries in different places) is cleaned first; clean forces it. When the old folder
    cannot be removed the build fails with a note. imgcore=True passes the FetchContent switches for the imgcore
    dependency (imgcore_defs)."""
    old = stale_cache(src, build)
    gen = (cache_values(build, ('CMAKE_GENERATOR',)) or {}).get('CMAKE_GENERATOR')
    if old:
        note(f'{what}: the CMake cache in {build} was made for {old}, so the build folder is cleaned')
        if not clean_build_dir(build):
            return False
    elif generator_switched(gen, GEN_ARGS, WINDOWS):
        note(f'{what}: {build} was made with the {gen} generator, so the build folder is cleaned')
        if not clean_build_dir(build):
            return False
    elif clean:
        note(f'{what}: cleaning {build} (--clean-build)')
        if not clean_build_dir(build):
            return False
    cfg = [CMAKE, '-S', src, '-B', build, '-DCMAKE_BUILD_TYPE=Release', '-DCMAKE_EXPORT_COMPILE_COMMANDS=ON']
    cfg += GEN_ARGS + [f'-D{d}' for d in defs]
    if imgcore:
        # harmless for a project without FetchContent: the unused variables are not warned about
        cfg += ['--no-warn-unused-cli'] + [f'-D{d}' for d in imgcore_defs(build)]
    rc = run(cfg, env=BUILD_ENV, quiet=True)
    if rc != 0 and any(
        m in getattr(run, 'out', '')
        for m in (
            'is different than the directory',
            'does not match the source',
            'Does not match the generator used previously',
            'generator platform',
        )
    ):
        note(
            f'{what}: the CMake cache does not fit this folder, so the build folder is cleaned once and configured again'
        )
        if not clean_build_dir(build):
            return False
        rc = run(cfg, env=BUILD_ENV, quiet=True)
    if rc != 0:
        if not report_fetch_failure(what, getattr(run, 'out', '')):
            note(f'cmake could not configure {what} (a missing compiler or library)')
        return False
    jobs = str(os.cpu_count() or 2)
    if run([CMAKE, '--build', build, '--config', 'Release', '-j', jobs], env=BUILD_ENV, quiet=True) != 0:
        note(f'the build of {what} failed')
        return False
    return True


def imgcore_defs(build):
    """FetchContent switches for the imgcore dependency of a library; -> list of cache definitions without -D.
    After the first fetch (<build>/_deps/imgcore-src exists) updates are off, so a later configure needs no network.
    MAGPIE_IMGCORE (a folder), else the folder imgcore next to this repository, replaces the download."""
    defs = []
    if (Path(build) / '_deps' / 'imgcore-src').is_dir():
        defs.append('FETCHCONTENT_UPDATES_DISCONNECTED=ON')
    v = os.environ.get('MAGPIE_IMGCORE', '').strip()
    local = Path(v).expanduser() if v else REPO.parent / 'imgcore'
    if local.is_dir():
        defs.append(f'FETCHCONTENT_SOURCE_DIR_IMGCORE={local.resolve()}')
    elif v:
        note(f'MAGPIE_IMGCORE={v} is not a folder, so imgcore is downloaded')
    return defs


def report_fetch_failure(what, out):
    """True after printing a message when the CMake output shows a failed FetchContent download of a dependency of
    what: it names the dependency (from the -populate target in the output, else unknown) and the retry command."""
    if not any(m in out for m in FETCH_ERRORS):
        return False
    m = re.search(r'([A-Za-z0-9_]+)-populate', out)
    dep = m.group(1) if m else 'a dependency'
    note(
        f'{what}: the download of {dep} failed (a network or proxy problem, or a wrong pinned tag). '
        f'Check the connection, then retry with: python launch.py --setup-only'
    )
    return True


def clone_sibling(name, url):
    """clone repository name next to this repository when it is missing; -> (folder or None, why).
    The remote comes from the caller (MAGPIE_SHARPLIB_GIT, MAGPIE_CRXFAST_GIT or the default URL)."""
    dest = REPO.parent / name
    if (dest / 'CMakeLists.txt').exists():
        return dest, 'present'
    git = shutil.which('git')
    if not git:
        return None, f'git is not installed; {install_hint("git")}'
    step(f'Downloading {name} from {url}')
    if run([git, 'clone', '--depth', '1', url, dest]) != 0:
        return None, (
            f'git clone {url} failed. Check the network and run launch.py again, or set '
            f'MAGPIE_{name.upper()}_GIT to another remote.'
        )
    return dest, 'cloned'


def sharplib_checkout():
    """-> (checkout folder or None, why). None with a reason when MAGPIE_SHARPLIB names a library, not a checkout"""
    v = os.environ.get('MAGPIE_SHARPLIB', '').strip()
    if v == '0':
        return None, 'MAGPIE_SHARPLIB=0 is not supported any more: libsharp is required'
    if v:
        p = Path(v).expanduser()
        if p.is_dir() and (p / 'CMakeLists.txt').exists():
            return p, 'MAGPIE_SHARPLIB'
        return None, f'MAGPIE_SHARPLIB={v} names a library or build folder; the launcher uses it as it is'
    return REPO.parent / 'sharplib', 'the sibling checkout'


SHARPLIB_HELP = (
    'libsharp (repository sharplib, ABI 4) is required, there is no Python fallback. Fix: clone sharplib '
    f'next to this repository ({SHARPLIB_URL}) or run launch.py, which clones it, then build it: '
    'cmake -S ../sharplib -B ../sharplib/build -DCMAKE_BUILD_TYPE=Release and '
    'cmake --build ../sharplib/build --config Release. For a checkout or build elsewhere set MAGPIE_SHARPLIB '
    'to its folder (MAGPIE_SHARPLIB=0 is not supported). A compiler and cmake are needed (step 2).'
)


CRXFAST_HELP = (
    'crxfast (CR3 metadata reader and fast decoder, ABI 2 with crxfast_read_meta) is required, there is no Python '
    f'fallback. Fix: clone crxfast next to this repository ({CRXFAST_URL}) or run launch.py, which clones it, then '
    'build it: cmake -S ../crxfast -B ../crxfast/build -DCMAKE_BUILD_TYPE=Release and '
    'cmake --build ../crxfast/build --config Release. For a checkout or build elsewhere set MAGPIE_CANON_CRXFAST '
    'to its folder (MAGPIE_CANON_CRXFAST=0 is not supported). A compiler and cmake are needed (step 2).'
)


def crxfast_checkout():
    """-> (checkout folder or None, why). None with a reason when MAGPIE_CANON_CRXFAST names a library or is 0; a folder
    of it with a CMakeLists.txt is a checkout to build"""
    v = os.environ.get('MAGPIE_CANON_CRXFAST', '').strip()
    if v == '0':
        return None, 'MAGPIE_CANON_CRXFAST=0 is not supported (crxfast reads the CR3 metadata)'
    if v:
        p = Path(v).expanduser()
        if p.is_dir() and (p / 'CMakeLists.txt').exists():
            return p, 'MAGPIE_CANON_CRXFAST'
        return None, f'MAGPIE_CANON_CRXFAST={v} names a library or build folder; the launcher uses it as it is'
    return REPO.parent / 'crxfast', 'the sibling checkout'


def build_crxfast(args):
    """step 4, required: crxfast. -> list of problems; raises Fail(EXIT_NATIVE) with the fix when the library cannot be
    built (a missing checkout, a failed build) or MAGPIE_CANON_CRXFAST=0. A MAGPIE_CANON_CRXFAST that names a library
    or build folder is used as it is (the probe in the summary checks it)."""
    cx, why = crxfast_checkout()
    if cx is None:
        if os.environ.get('MAGPIE_CANON_CRXFAST', '').strip() == '0':
            raise Fail(EXIT_NATIVE, f'crxfast: {why}. {CRXFAST_HELP}')
        note(f'crxfast: {why}')
        return []
    if not (cx / 'CMakeLists.txt').exists() and why == 'the sibling checkout':
        got, reason = clone_sibling('crxfast', os.environ.get('MAGPIE_CRXFAST_GIT', '').strip() or CRXFAST_URL)
        if got is None:
            raise Fail(EXIT_NATIVE, f'crxfast: {reason} {CRXFAST_HELP}')
    if not (cx / 'CMakeLists.txt').exists():
        raise Fail(EXIT_NATIVE, f'crxfast: no checkout at {cx}. {CRXFAST_HELP}')
    note(f'crxfast at {cx} ({why})')
    # --portable: x86-64-v3 (AVX2, BMI2, FMA; Intel Skylake and AMD Zen 1 and later) in place of -march=native
    defs = ['CRXFAST_MARCH=x86-64-v3'] if args.portable else []
    if args.portable:
        note('crxfast: portable, built for x86-64-v3 (needs AVX2, BMI2 and FMA)')
    if not cmake_build(cx, cx / 'build', defs, 'crxfast', args.clean_build, imgcore=True):
        raise Fail(EXIT_NATIVE, f'crxfast did not build (see the lines above). {CRXFAST_HELP}')
    return []


def build_all(args, tools):
    """steps 3 and 4; -> list of problems"""
    problems = []
    if args.no_build:
        note('skipped (--no-build)')
        return problems
    if not tools['cmake'] or not tools['compiler']:
        missing = [t for t in ('cmake', 'compiler') if not tools[t]]
        note(
            f'{" and ".join(missing)} not found: nothing is built, so libsharp must already be built (the summary checks it)'
        )
        return problems

    prepare_toolchain()
    if os.environ.get('MAGPIE_NATIVE'):
        note(f'field/native: MAGPIE_NATIVE={os.environ["MAGPIE_NATIVE"]} is set, so the kernels are not built here')
    else:
        defs = ['FOCUSKERN_NATIVE=OFF'] if args.portable else ['FOCUSKERN_NATIVE=ON']
        note('field/native (libfocuskern, libboxkern)' + (', portable' if args.portable else ', tuned for this CPU'))
        if not cmake_build(
            REPO / 'field' / 'native', REPO / 'field' / 'native' / 'build', defs, 'field/native', args.clean_build
        ):
            problems.append('field/native did not build: the optional compiled kernels are off, numpy kernels are used')

    problems += build_sharplib(args)
    problems += build_crxfast(args)
    problems += build_facade(args)
    return problems


def imgcore_checkout():
    """(folder or None, why) of the imgcore checkout the facade builds from: MAGPIE_IMGCORE, else ../imgcore"""
    v = os.environ.get('MAGPIE_IMGCORE', '').strip()
    if v:
        p = Path(v).expanduser()
        return (
            (p, 'MAGPIE_IMGCORE')
            if (p / 'facade' / 'CMakeLists.txt').exists()
            else (None, f'MAGPIE_IMGCORE={v} has no facade/')
        )
    p = REPO.parent / 'imgcore'
    return (
        (p, 'the sibling checkout')
        if (p / 'facade' / 'CMakeLists.txt').exists()
        else (None, 'no imgcore checkout next to this repository')
    )


def build_facade(args):
    """step 4, optional: the imgcore facade (libimgcore_facade, field/facade.py), one library over crxfast and sharplib that
    serves the first pass's RAW and JPEG reads in single calls and keeps a frame's decodes for a re-rate. Built in
    <imgcore>/facade/build from the imgcore checkout (MAGPIE_IMGCORE or ../imgcore) against the sharplib and crxfast checkouts
    used above, as they are (no pins). -> list of problems: a missing checkout or a failed build leaves the facade off, and
    the viewer runs the same readings through the separate libraries."""
    ic, why = imgcore_checkout()
    if ic is None:
        note(f'imgcore facade: {why}; skipped (optional: the viewer reads through the separate libraries)')
        return []
    sl, _ = sharplib_checkout()
    cx, _ = crxfast_checkout()
    if not (sl and (sl / 'CMakeLists.txt').exists() and cx and (cx / 'CMakeLists.txt').exists()):
        note('imgcore facade: needs the sharplib and crxfast checkouts; skipped')
        return []
    note(f'imgcore facade from {ic} ({why})')
    defs = [f'IMC_SHARPLIB_DIR={sl.resolve()}', f'IMC_CRXFAST_DIR={cx.resolve()}', 'IMC_BUILD_TESTS=OFF']
    defs += ['SHARP_BUILD_TESTS=OFF'] + (['CRXFAST_MARCH=x86-64-v3'] if args.portable else [])
    if not cmake_build(ic / 'facade', ic / 'facade' / 'build', defs, 'imgcore facade', args.clean_build):
        return ['the imgcore facade did not build: it stays off, the separate libraries serve every reading']
    return []


def build_sharplib(args):
    """step 4, required: libsharp. -> list of problems; raises Fail(EXIT_NATIVE) with the fix when the library
    cannot be built (a missing checkout, a failed build) or MAGPIE_SHARPLIB=0. A MAGPIE_SHARPLIB that names a
    library or build folder is used as it is (the probe in the summary checks it)."""
    problems = []
    sl, why = sharplib_checkout()
    if sl is None:
        if os.environ.get('MAGPIE_SHARPLIB', '').strip() == '0':
            raise Fail(EXIT_NATIVE, f'sharplib: {why}. {SHARPLIB_HELP}')
        note(f'sharplib: {why}')
        return problems
    if not (sl / 'CMakeLists.txt').exists() and why == 'the sibling checkout':
        got, reason = clone_sibling('sharplib', os.environ.get('MAGPIE_SHARPLIB_GIT', '').strip() or SHARPLIB_URL)
        if got is None:
            raise Fail(EXIT_NATIVE, f'sharplib: {reason} {SHARPLIB_HELP}')
    if not (sl / 'CMakeLists.txt').exists():
        raise Fail(EXIT_NATIVE, f'sharplib: no checkout at {sl}. {SHARPLIB_HELP}')
    note(f'sharplib at {sl} ({why})')
    if not cmake_build(sl, sl / 'build', ['SHARP_BUILD_TESTS=OFF'], 'sharplib', args.clean_build, imgcore=True):
        raise Fail(EXIT_NATIVE, f'sharplib did not build (see the lines above). {SHARPLIB_HELP}')
    return problems


# ---- step 5: detector models ----


def models_dir():
    v = os.environ.get('MAGPIE_MODELS', '').strip()
    if v:
        return Path(v).expanduser()
    data = data_dir()
    return data / '_models' if data else REPO / 'models'


def have_model(d):
    if os.environ.get('MAGPIE_SUBJECT_MODEL'):
        m = Path(os.environ['MAGPIE_SUBJECT_MODEL'])
        return (m if m.is_absolute() else d / m).exists()
    return any((d / m).exists() for m in DET_MODELS)


def have_seg_model(d):
    """-> whether d holds a mask-giving detector model (the seg/m files); the box-only yolo11n/s do not count, so they do not stop the seg export"""
    if os.environ.get('MAGPIE_SUBJECT_MODEL'):
        return have_model(d)
    return any((d / m).exists() for m in SEG_MODELS)


def export_venv():
    data = data_dir()
    return data / '_venv_yolo_export' if data else REPO / '.venv-yolo-export'


def _interactive():
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, ValueError, OSError):
        return False


def want_models(args, d):
    """-> whether to get the detector models into d (asked on a terminal; --get-models says yes)"""
    det = not (have_seg_model(d) and (d / 'yolo11m-seg.ncnn.param').exists())
    if not det:
        return False
    if args.get_models and not args.check_only:
        return True
    if args.no_install or args.check_only or args.non_interactive or not _interactive():
        return False
    if have_seg_model(d):  # without the ncnn files alone, only --get-models exports them
        return False
    note(
        f'no subject detector model in {d}; without one T selects a subject by dragging a box and tracks it '
        f'with the Template Tracker (a box only, no subject mask)'
    )
    try:
        ans = input('   Get the YOLO11 detector models now (downloads the export tools, about 1-2 GB, once)? [y/N] ')
    except (EOFError, OSError):
        return False
    return ans.strip().lower() in ('y', 'yes')


def export_python(args):
    """-> (Python of export_venv() with ultralytics and CPU torch, or None; problem or None). The export
    tools stay in their own environment, kept for later exports, not in the viewer's environment."""
    venv = export_venv()
    py = venv_python(venv)
    if py.exists() and venv_problem(venv) is None and importable(py, 'ultralytics'):
        return py, None
    note(f'export tools (ultralytics, CPU torch; about 1-2 GB) go into {venv}')
    if os.path.lexists(venv) and (read_cfg(venv) is not None or not any(venv.iterdir())) and venv_problem(venv):
        note(f'{venv} is broken ({venv_problem(venv, fix=False)}); it is made again')
        rmtree(venv)
    if not py.exists():
        try:
            base = find_base_python()
        except Fail as e:
            return None, e.msg
        if not create_venv(venv, base, args):
            return None, f'could not create {venv}'
    if sys.platform != 'darwin':  # the CPU wheels of torch are enough and far smaller than the CUDA ones
        pip_install(py, 'torch', 'torchvision', '--index-url', 'https://download.pytorch.org/whl/cpu')
    if not pip_install(py, 'ultralytics'):
        return None, 'pip could not install ultralytics'
    return py, None


BIRD_EYE_MODEL = 'bird_eye_pose_v0_320.onnx'  # the Part Stage's bird model (field/parts.py FILES['bird']): exported by tools/export_bird_eye.py
PART_MODELS = [  # the Part Stage's models (field/parts.py): file in the models folder, URL, SHA-256 of the file, source archive (url, SHA-256, member)
    (
        'rtmpose-m_body7_256x192.onnx',
        'https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/'
        'rtmpose-m_simcc-body7_pt-body7_420e-256x192-e48f03d0_20230504.zip',
        'f7fbb6c5c11a1bb70f3d445e4ddec5d144ea89ad5649c081ef976f9b24a0b741',
        '5c0a4bf67953e6d2ac43ce15e77dc9d5d354ae18430a47d2c5963a7bc5683e3c',
    ),
    (
        'rtmpose-m_ap10k_256x256.onnx',
        'https://download.openmmlab.com/mmpose/v1/projects/rtmposev1/onnx_sdk/'
        'rtmpose-m_simcc-ap10k_pt-aic-coco_210e-256x256-7a041aa1_20230206.zip',
        '2d75445331cf2f21d6e164430f96ffa765cd874872965ae1736932dda03987f0',
        '1cfd1c86e0d9e5d5f95178bcd95ee9a4e8386a624cd3c57519f27ff58cac7f28',
    ),
    (
        'yunet_2023mar.onnx',
        'https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx',
        '',
        '8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4',
    ),
]


def get_part_models(d):
    """download the Part Stage models (PART_MODELS) into the models folder d, each checked against its SHA-256;
    -> list of problems. RTMPose (OpenMMLab MMPose: the body7 person model and the AP-10K animal model) is
    Apache-2.0, YuNet (OpenCV Zoo) is MIT; the bird eye model is only announced (BIRD_EYE_MODEL); see NOTICE and docs/getting-started/DETECTOR.md"""
    import tempfile
    import urllib.request
    import zipfile

    def sha(path):
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for b in iter(lambda: f.read(1 << 20), b''):
                h.update(b)
        return h.hexdigest()

    d.mkdir(parents=True, exist_ok=True)
    problems = []
    for name, url, zsha, msha in PART_MODELS:
        dst = d / name
        if dst.exists() and sha(dst) == msha:
            note(f'{name}: already there')
            continue
        with tempfile.TemporaryDirectory(dir=d) as tmp:
            got = Path(tmp) / 'dl'
            try:
                note(f'{name}: downloading {url}')
                with urllib.request.urlopen(url, timeout=120) as r, open(got, 'wb') as f:
                    shutil.copyfileobj(r, f)
                if zsha:
                    if sha(got) != zsha:
                        problems.append(f'{name}: the downloaded archive does not match its SHA-256')
                        continue
                    with zipfile.ZipFile(got) as z:
                        m = [n for n in z.namelist() if n.endswith('end2end.onnx')]
                        if len(m) != 1:
                            problems.append(f'{name}: no end2end.onnx in the archive')
                            continue
                        got = Path(z.extract(m[0], tmp))
                if sha(got) != msha:
                    problems.append(f'{name}: the model does not match its SHA-256')
                    continue
                shutil.move(str(got), str(dst))
                note(f'{name}: done')
            except Exception as e:
                problems.append(f'{name}: {type(e).__name__}: {e}')
    if not (d / BIRD_EYE_MODEL).exists():  # no download: the weights ship as .pt only, so the user exports them once
        note(
            f'{BIRD_EYE_MODEL}: not there (birds use the classical eye detector until it is). Export it with a Python '
            f'that has ultralytics and torch (the viewer does not need them): python {REPO / "tools" / "export_bird_eye.py"} '
            f'--out {d}'
        )
        note(
            '  the weights are MIT (Hugging Face synthet/eye-pose-v0), trained with Ultralytics (AGPL-3.0) on CUB-200-2011 (non-commercial image terms); see NOTICE'
        )
    return problems


def export_models(d, args):
    """download the YOLO11 weights and export the ONNX and ncnn models into d; -> list of problems"""
    note('the YOLO11 weights are AGPL-3.0 (or an Ultralytics enterprise license); see NOTICE')
    py, why = export_python(args)
    if py is None:
        return [why]
    d.mkdir(parents=True, exist_ok=True)
    problems = []
    if not (d / EXPORT_PT).exists():  # ultralytics downloads the weights into the working folder
        run([py, '-c', f'from ultralytics import YOLO; YOLO({EXPORT_PT!r})'], cwd=d)
    if not (d / 'yolo11m-seg.onnx').exists():
        yolo = Path(py).with_name('yolo.exe' if WINDOWS else 'yolo')
        if run([yolo, 'export', f'model={EXPORT_PT}', 'format=onnx', 'imgsz=640', 'dynamic=True'], cwd=d) != 0:
            problems.append('the ONNX export failed')
    if not (d / 'yolo11m-seg.ncnn.param').exists():
        if run([py, REPO / 'tools' / 'det_export_ncnn.py', d / EXPORT_PT, '--out', d]) != 0:
            problems.append('the ncnn export failed (the detector still runs on onnxruntime)')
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
    info = boxbackend.resolve('auto')  # raises SharplibMissing (with the build commands) when libsharp is unusable
    return {'name': info['name'], 'reason': info['reason'], 'line': boxbackend.describe(info),
            'sharplib': info['sharplib']}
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
def raw():
    from field import rawcrop
    ok, msg = rawcrop.available()
    try:
        import rawpy
        rp = rawpy.__version__
    except ImportError:
        rp = None
    from field import fastmeta
    try:
        fastmeta._lib()
        meta = None
    except fastmeta.CrxfastMissing as e:
        meta = str(e).splitlines()[0]
    return {'available': bool(ok), 'reason': msg, 'crxfast': rawcrop._crx.get('lib') is not None, 'rawpy': rp,
            'meta_error': meta}
grab('turbojpeg', tj)
grab('raw', raw)
grab('native', native)
grab('box', box)
grab('subject_cpu', subj)
grab('detector', det)
sys.stdout.flush()
print('MAGPIEPROBE' + json.dumps(out, default=str))
'''


def probe(py, detector):
    try:
        p = subprocess.run(
            [str(py), '-c', PROBE, str(REPO), 'off' if detector == 'off' else 'on'],
            cwd=REPO,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=900,
            env=dict(os.environ, PYTHONIOENCODING='utf-8'),
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Fail(EXIT_PROBE, f'the backend probe could not run under {py}: {e}')
    for line in p.stdout.splitlines():
        if line.startswith('MAGPIEPROBE'):
            return json.loads(line[len('MAGPIEPROBE') :])
    say(p.stderr[-4000:])
    raise Fail(EXIT_PROBE, f'the backend probe failed under {py} (exit {p.returncode}); see the output above')


def ok(flag):
    return 'yes' if flag else 'NO '


def summary(res, tools, args, mdir):
    """print the summary; -> (detector on/off for the viewer, list of blocking problems)"""
    blocking = []
    tj = res['turbojpeg']
    if not tj.get('available'):
        blocking.append((EXIT_TOOLS, f'libjpeg-turbo 3 is required and was not found: {install_hint("turbojpeg")}'))
    say(f'   [{ok(tj.get("available"))}] libjpeg-turbo (required)')
    say(
        f'   [{ok(tools["exiftool"])}] exiftool (recommended)'
        + ('' if tools['exiftool'] else f': {install_hint("exiftool")}')
    )

    nat = res['native']
    say(f'   [{ok(nat.get("available"))}] compiled kernels libfocuskern: {nat.get("reason") or nat.get("error", "")}')
    box = res['box']
    if 'error' in box:
        say(f'   [NO ] C++ sharpness library libsharp (required): {box["error"]}')
        blocking.append((EXIT_NATIVE, f'libsharp is required and does not load: {box["error"]}'))
    else:
        sl = box['sharplib'] or {}
        say(f'   [{ok(sl.get("available"))}] C++ sharpness library libsharp: {sl.get("reason", "")}')
        say(f'   box backend: {box["name"]}  ({box["reason"]})')
    raw = res.get('raw') or {}
    if 'error' in raw:
        say(f'   [NO ] CR3 decoder for the RAW switch: {raw["error"]}')
        blocking.append((EXIT_NATIVE, f'crxfast is required and the probe failed: {raw["error"]}\n{CRXFAST_HELP}'))
    else:
        if raw.get('meta_error'):
            say(f'   [NO ] CR3 metadata reader crxfast (required): {raw["meta_error"]}')
            blocking.append(
                (EXIT_NATIVE, f'crxfast is required and does not load: {raw["meta_error"]}\n{CRXFAST_HELP}')
            )
        else:
            say('   [yes] CR3 metadata reader crxfast (required)')
        dec = (
            'crxfast (fast)'
            if raw.get('crxfast')
            else ('rawpy (slower, whole frame)' if raw.get('available') else 'none')
        )
        say(f'   [{ok(raw.get("available"))}] CR3 decoder for the RAW switch: {dec}; {raw.get("reason", "")}')
        say(
            f'   [{ok(raw.get("rawpy"))}] rawpy'
            + (f' {raw["rawpy"]}' if raw.get('rawpy') else ': not importable (pip install rawpy)')
        )
    sc = res['subject_cpu']
    say(
        f'   [{ok(sc.get("available"))}] Subject-mode measurement (libsharp Subject calls)'
        + ('' if sc.get('available') else f': {sc.get("reason") or sc.get("error", "")}')
    )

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
        say(
            f'   [NO ] subject detector: {why}. T then selects a subject by dragging a box (Template Tracker, no mask).'
        )
    best = box.get('name') == 'cpp' and sc.get('available') and det_on and raw.get('crxfast')
    say(
        '\n   Best mode: '
        + (
            'all backends are in place.'
            if best
            else 'not every backend is in place; the viewer falls back as listed above.'
        )
    )
    return ('on' if det_on else 'off'), blocking


# ---- step 7: launch ----


def roots_from(args):
    roots = list(args.roots)
    if not roots:
        env = os.environ.get('MAGPIE_ROOTS') or os.environ.get('MAGPIE_RAWS') or ''
        for r in (x for x in env.split(os.pathsep) if x):
            if Path(r).expanduser().is_dir():
                roots.append(str(Path(r).expanduser()))
            else:
                note(f'skipping missing root: {r}')
    return roots


def port_free(host, port):
    """True when the viewer can bind host:port. Matches the server: ThreadingHTTPServer sets SO_REUSEADDR on POSIX,
    so connections left in TIME_WAIT by a viewer that just stopped do not count as use, while a live listener does.
    On Windows SO_REUSEADDR allows port stealing, so it stays off and SO_EXCLUSIVEADDRUSE is set when present."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if not WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        elif hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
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
    dirs = [os.environ.get('MAGPIE_STATE'), state_dir, REPO / 'field' / '_viewer']
    for d in dict.fromkeys(str(x) for x in dirs if x):
        try:
            pid = int((Path(d) / 'viewer.pid').read_text().strip())
            os.kill(pid, 0)
        except (OSError, ValueError):
            continue
        try:  # a stale file may name a reused PID
            if b'af_viewer.py' not in Path(f'/proc/{pid}/cmdline').read_bytes():
                continue
        except OSError:
            pass  # no /proc (macOS): trust the live PID
        return pid
    return None


def parse_args(argv):
    ap = argparse.ArgumentParser(
        description=__doc__.split('\n')[0],
        epilog='Options after "--" are passed to af_viewer.py. Exit codes: 0 ok; 2 usage; 10 no usable '
        'Python; 11 virtual environment; 12 packages; 13 backend; 14 system tools; 15 probe; '
        '17 port in use. The last line starts with MAGPIE-LAUNCHER:.',
    )
    ap.add_argument(
        'roots',
        nargs='*',
        help='folders with CR3/JPG files (default: MAGPIE_ROOTS, else MAGPIE_RAWS, else the folders opened last time)',
    )
    ap.add_argument(
        '--setup-only',
        action='store_true',
        help='install, build and repair everything without any prompt, print the summary, do not start the viewer '
        '(for an installer)',
    )
    ap.add_argument(
        '--check-only',
        action='store_true',
        help='change nothing (no install, build, repair or download); print the summary of what works, do not start the viewer',
    )
    ap.add_argument(
        '--non-interactive', action='store_true', help='never ask a question (also when stdin is a terminal)'
    )
    ap.add_argument(
        '--no-install',
        action='store_true',
        help='do not create, repair or recreate a virtual environment, do not install packages',
    )
    ap.add_argument(
        '--no-system-install',
        action='store_true',
        help='do not install system tools (libjpeg-turbo, exiftool, cmake, a compiler) with winget, brew or the package manager',
    )
    ap.add_argument('--no-build', action='store_true', help='do not build the compiled parts')
    ap.add_argument(
        '--clean-build',
        action='store_true',
        help='delete the CMake build folders (only ones with a CMakeCache.txt) before building',
    )
    ap.add_argument(
        '--portable',
        action='store_true',
        help='build field/native without -march=native and crxfast for x86-64-v3 (AVX2; Intel Skylake, AMD Zen 1 and later), for a copy that runs on other CPUs',
    )
    ap.add_argument(
        '--get-sharplib',
        action='store_true',
        help='accepted and ignored: a missing sharplib or crxfast checkout is always cloned',
    )
    ap.add_argument(
        '--get-models',
        '--export-models',
        dest='get_models',
        action='store_true',
        help='download and export the YOLO11 detector models into the models folder when they are missing, '
        'without asking (otherwise it is asked on a terminal)',
    )
    ap.add_argument(
        '--get-part-models',
        dest='get_part_models',
        action='store_true',
        help='download the experimental Part Stage models (RTMPose person and animal, YuNet; about 110 MB) into the models folder',
    )
    ap.add_argument(
        '--no-detector', action='store_true', help='skip the detector: no install, start with --detector off'
    )
    ap.add_argument('--venv', help='virtual environment to use or create (default: see the description)')
    ap.add_argument(
        '--host',
        default=os.environ.get('MAGPIE_HOST', '127.0.0.1'),
        help='bind address (default MAGPIE_HOST, else 127.0.0.1: this computer only)',
    )
    ap.add_argument('--lan', action='store_true', help='serve the whole local network (--host 0.0.0.0)')
    ap.add_argument(
        '--port',
        type=int,
        default=int(os.environ.get('MAGPIE_PORT', '8052')),
        help='port (default MAGPIE_PORT, else 8052)',
    )
    ap.add_argument(
        '--state-dir',
        default=os.environ.get('MAGPIE_STATE'),
        help='the viewer\'s state folder (default MAGPIE_STATE, else field/_viewer)',
    )
    ap.add_argument(
        '--owner',
        default=os.environ.get('MAGPIE_VIEWER_OWNER'),
        help='who starts the viewer: user (default, env MAGPIE_VIEWER_OWNER), agent or agent:<session>',
    )
    ap.add_argument('--command-file', help=argparse.SUPPRESS)  # used by viewer.sh: write the command, do not start
    args = ap.parse_args(argv)
    if args.setup_only and args.check_only:
        ap.error('--setup-only and --check-only exclude each other')
    if args.setup_only:
        args.non_interactive = True
    return args


def absolute(args):
    """the launcher works from the repository folder, so every path from the command line is made absolute first"""

    def ab(x):
        return os.path.abspath(os.path.expanduser(x)) if x else x

    args.roots = [ab(r) for r in args.roots]
    args.venv, args.state_dir, args.command_file = ab(args.venv), ab(args.state_dir), ab(args.command_file)


def want_ninja_install(args):
    """-> whether to install Ninja with winget now: only when the launcher runs on a terminal and the answer is yes.
    Unattended runs, --non-interactive and --no-system-install never install it; the Visual Studio generator
    builds without Ninja."""
    if getattr(args, 'no_system_install', False) or getattr(args, 'non_interactive', False) or not _interactive():
        return False
    try:
        ans = input('   Install Ninja (a faster CMake generator) with winget now? [y/N] ')
    except (EOFError, OSError):
        return False
    return ans.strip().lower() in ('y', 'yes')


def ensure_tools(args, modify):
    """step 2: find, and where allowed install, libjpeg-turbo, exiftool, cmake and a compiler; -> the tools dict"""
    if WINDOWS:
        find_windows_tool('turbojpeg.dll', [r'C:\libjpeg-turbo64\bin', r'C:\libjpeg-turbo-gcc64\bin'])
        find_windows_tool('exiftool.exe', [])
    if not have_turbojpeg() and modify:
        note('libjpeg-turbo (required) is missing')
        if system_install('turbojpeg', args) and WINDOWS:
            find_windows_tool('turbojpeg.dll', [r'C:\libjpeg-turbo64\bin'])
    if not shutil.which('exiftool') and modify:
        if system_install('exiftool', args) and WINDOWS:
            find_windows_tool('exiftool.exe', [])
    building = modify and not args.no_build
    have_cmake = bool(find_cmake())

    have_ninja = bool(find_ninja())
    if WINDOWS and building and not have_ninja:
        if want_ninja_install(args):
            if system_install('ninja', args):
                have_ninja = bool(find_ninja())
        else:
            note(
                f'ninja not installed (the Visual Studio generator is used without it); '
                f'to install it: {install_hint("ninja")}'
            )

    compiler = has_compiler()
    if building and not compiler and system_install('compiler', args):
        compiler = has_compiler()
    if building and not have_cmake and compiler and system_install('cmake', args):
        have_cmake = bool(find_cmake())

    tools = dict(
        exiftool=bool(shutil.which('exiftool')),
        cmake=have_cmake,
        compiler=compiler,
        ninja=have_ninja,
    )
    note('libjpeg-turbo: ' + ('found' if have_turbojpeg() else f'missing ({install_hint("turbojpeg")})'))
    for t in ('cmake', 'compiler'):
        note(f'{t}: ' + ('found' if tools[t] else f'missing ({install_hint(t)}); needed to build libsharp'))
    if WINDOWS:
        note('ninja: ' + ('found' if tools['ninja'] else f'missing ({install_hint("ninja")})'))
    note('exiftool: ' + ('found' if tools['exiftool'] else f'missing, recommended ({install_hint("exiftool")})'))
    return tools


def setup(args, modify):
    """steps 1 to 6; -> (py, mdir, res, tools, problems, blocking)"""
    problems = []
    step('1. Python environment')
    py, how = pick_python(args)
    py = Path(os.path.abspath(os.path.expanduser(str(py))))
    ver = py_version(py)
    if ver is None:
        raise Fail(EXIT_PYTHON, f'{py} does not run; set MAGPIE_PY to a working Python, or remove MAGPIE_PY')
    note(f'{py} (Python {".".join(map(str, ver))}, {how})')
    if ver[:2] < MIN_PY:
        note(f'warning: the viewer needs Python {MIN_PY[0]}.{MIN_PY[1]} or newer')
    if modify and not in_venv(py):
        note('this Python is not a virtual environment, so the launcher installs nothing into it')
    problems += ensure_packages(py, args)

    step('2. System tools')
    tools = ensure_tools(args, modify)

    step('3-4. Compiled kernels, the C++ sharpness library and the CR3 decoder')
    if args.check_only:
        note('skipped (--check-only changes nothing)')
    else:
        problems += build_all(args, tools)

    step('5. Subject detector')
    mdir = models_dir()
    if args.no_detector:
        note('skipped (--no-detector)')
    else:
        note(f'models folder: {mdir}')
        if want_models(args, mdir):
            problems += export_models(mdir, args)
        elif not have_model(mdir):
            note('no model found; --get-models downloads and exports it (see docs/getting-started/DETECTOR.md)')
        if args.get_part_models and not args.check_only:
            problems += get_part_models(mdir)

    step('6. Summary')
    res = probe(py, 'off' if args.no_detector else 'on')
    _, blocking = summary(res, tools, args, mdir)
    for p in problems:
        note(f'problem: {p}')
    for _, p in blocking:
        note(f'BLOCKING: {p}')
    return py, res, problems, blocking


def start_viewer(args, py, host):
    """step 7; -> exit code (on Linux and macOS this replaces the process)"""
    step('7. Start the viewer')
    roots = roots_from(args)
    if not roots:
        note('no folder given: the viewer shows the folders opened last time, or the page asks you to choose one')
    if not port_free(host, args.port):
        bg = background_viewer(args.state_dir)
        if bg:
            raise Fail(
                EXIT_PORT,
                f'port {args.port} on {host} is in use by the background viewer that ./viewer.sh start '
                f'launched (PID {bg}). Stop it with ./viewer.sh stop (or restart it with '
                f'./viewer.sh restart), or pick another port with --port.',
            )
        raise Fail(
            EXIT_PORT,
            f'port {args.port} on {host} is in use: another viewer may be running. Pick another with '
            f'--port, or stop the other one.',
        )
    if host not in ('127.0.0.1', 'localhost', '::1'):
        note(
            f'warning: --host {host} serves the viewer to every computer that can reach this one. '
            f'The viewer has no login.'
        )
    cmd = [
        str(py),
        str(REPO / 'af_viewer.py'),
        *roots,
        '--host',
        host,
        '--port',
        str(args.port),
        '--det-mode',
        'fast',
    ]
    if args.no_detector:  # otherwise the viewer decides itself, so MAGPIE_DETECTOR still applies
        cmd += ['--detector', 'off']
    if args.state_dir:
        cmd += ['--state-dir', args.state_dir]
    if args.owner:
        cmd += ['--owner', args.owner]
    cmd += args.passthrough
    if args.command_file:  # viewer.sh start: it runs the command in the background itself
        Path(args.command_file).parent.mkdir(parents=True, exist_ok=True)
        Path(args.command_file).write_text('\0'.join(cmd) + '\0')
        note(f'command written to {args.command_file}')
        return 0
    note('$ ' + ' '.join(cmd))
    sys.stdout.flush()
    if WINDOWS:  # os.exec* on Windows detaches the console; wait for the child instead
        try:
            rc = subprocess.call(cmd, cwd=REPO)
        except KeyboardInterrupt:
            return 130
        say(f'MAGPIE-LAUNCHER: the viewer exited with code {rc}')
        return rc
    os.chdir(REPO)
    os.execv(cmd[0], cmd)


def finish(code, msg):
    """the one last line an installer reads"""
    if code == 0:
        say(f'MAGPIE-LAUNCHER: OK{(" - " + msg) if msg else ""}')
    else:
        say(f'MAGPIE-LAUNCHER: FAILED (exit {code}, {EXIT_CLASS.get(code, "error")}): {msg}')
    return code


def _main():
    argv = sys.argv[1:]
    passthrough = []
    if '--' in argv:
        i = argv.index('--')
        argv, passthrough = argv[:i], argv[i + 1 :]
    args = parse_args(argv)
    args.passthrough = passthrough
    absolute(args)
    host = '0.0.0.0' if args.lan else args.host
    modify = not (args.no_install or args.check_only)
    os.environ.setdefault('PIP_NO_INPUT', '1')  # nothing may ask a question
    os.environ.setdefault('PIP_DISABLE_PIP_VERSION_CHECK', '1')
    os.environ.setdefault('GIT_TERMINAL_PROMPT', '0')
    os.chdir(REPO)  # the launcher runs from any folder

    say(
        f'Magpie launcher: {REPO}  ({platform.system()} {platform.machine()}, launcher Python '
        f'{platform.python_version()})'
    )
    py, res, problems, blocking = setup(args, modify)
    if blocking:
        raise Fail(blocking[0][0], '; '.join(m for _, m in blocking))
    what = 'checked, nothing changed' if args.check_only else 'set up'
    tail = f'{what}, {len(problems)} warning(s): ' + '; '.join(problems) if problems else what
    if args.check_only or args.setup_only:
        return finish(0, tail)
    finish(0, tail)
    return start_viewer(args, py, host)


def main():
    _console_safe()
    try:
        return _main()
    except Fail as e:
        return finish(e.code, e.msg)
    except KeyboardInterrupt:
        say('MAGPIE-LAUNCHER: interrupted')
        return 130
    except SystemExit as e:
        if isinstance(e.code, str):
            return finish(EXIT_INTERNAL, e.code)
        if e.code:
            return finish(int(e.code), 'the command line is not valid (see the message above)')
        return 0
    except Exception as e:
        import traceback

        traceback.print_exc()
        return finish(EXIT_INTERNAL, f'unexpected error {type(e).__name__}: {e}')


if __name__ == '__main__':
    sys.exit(main())
