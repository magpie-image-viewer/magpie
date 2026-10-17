# SPDX-License-Identifier: GPL-3.0-or-later
"""GPU inference backends for the bird detector (field/subject.py).

subject.py runs YOLO11(-seg) through an onnxruntime InferenceSession. This module adds
an ncnn + Vulkan backend behind the same small interface (get_inputs()[0].name/.shape,
run(None, {name: x}) -> [output0, output1]), so subject.py's letterbox, decode, NMS and
masks stay the same code for every backend.

Selection (MAGPIE_DET_BACKEND):
  auto (default)  ncnn on a Vulkan GPU when the ncnn package, a GPU and the ncnn model
                  files are there; otherwise onnxruntime (subject.py's providers, CPU
                  fallback). A backend that fails to initialise falls back to onnxruntime.
  ncnn            same as auto, but says on stderr why it falls back to onnxruntime.
  ort             onnxruntime only (MAGPIE_ORT_PROVIDERS picks the providers, e.g.
                  WebGpuExecutionProvider with the onnxruntime-webgpu package).

ncnn model: the ONNX model's stem plus .ncnn.param / .ncnn.bin in the same folder
(yolo11m-seg.onnx -> yolo11m-seg.ncnn.param, yolo11m-seg.ncnn.bin), or MAGPIE_NCNN_MODEL
(path to the .param file; the .bin next to it). The .param is a pnnx dynamic-shape
export with the anchor decode removed (tools/det_export_ncnn.py): it exposes the raw
head blobs (dist, cls0-2, coef0-2, proto) and decode_raw() rebuilds exactly the ONNX
model's output0 (cx, cy, w, h, 80 class scores, 32 mask coefficients per anchor) and
output1 (protos).

Other environment:
  MAGPIE_NCNN_FP16     1: fp16 storage and arithmetic on the GPU; 0: fp32, closest to the
                    CPU results. Unset: fp16 when MAGPIE_DET_MODE=fast (the viewer's
                    default), else fp32 (fp16_wanted())
  MAGPIE_NCNN_GPU      Vulkan device index (default: ncnn's default device)
  MAGPIE_NCNN_THREADS  CPU threads for layers ncnn runs on the CPU (default 1)
  MAGPIE_DET_SHARE=0   serve_in_thread() does nothing: every worker opens its own GPU session
  MAGPIE_DET_SERVER    set by serve_in_thread() / serve_in_process() for the clients (socket of the shared
                    session); open_gpu() connects to it (RemoteSession)
"""

import os
import sys
from pathlib import Path

import numpy as np

STRIDES = (8, 16, 32)
_RAW = ('dist', 'cls0', 'cls1', 'cls2', 'coef0', 'coef1', 'coef2', 'proto')


def fp16_wanted():
    """the ncnn session runs fp16: MAGPIE_NCNN_FP16 when it is set (1 / 0), else MAGPIE_DET_MODE=fast. A child
    process (serve_in_process) inherits both from the environment of its parent at the time it starts"""
    v = (os.environ.get('MAGPIE_NCNN_FP16') or '').strip()
    if v:
        return v == '1'
    return (os.environ.get('MAGPIE_DET_MODE') or '').strip().lower() == 'fast'


def backend_name():
    b = (os.environ.get('MAGPIE_DET_BACKEND') or 'auto').strip().lower()
    return b if b in ('auto', 'ncnn', 'ort') else 'auto'


def ncnn_model(onnx_path):
    """(param, bin) of the ncnn model for onnx_path, or None when the files are missing"""
    env = os.environ.get('MAGPIE_NCNN_MODEL')
    p = Path(env) if env else Path(onnx_path).with_suffix('.ncnn.param')
    b = p.with_suffix('.bin') if p.suffix == '.param' else None
    if b is None or not p.is_file() or not b.is_file():
        return None
    return p, b


class _Input:
    name = 'images'
    shape = ['batch', 3, 'height', 'width']


def decode_raw(dist, cls, coef, proto, hw):
    """raw head blobs -> (output0 (1, 4 + 80 [+ 32], A), output1 (1, 32, ph, pw) or None) like the
    ONNX export: box (cx, cy, w, h) in input px from the DFL distances (dist, (4, A): left,
    top, right, bottom in grid cells) and the anchor centres; class scores through sigmoid.
    cls, coef: per-level (C, H_l * W_l) arrays for strides 8, 16, 32; hw: input (H, W)."""
    H, W = hw
    ax, ay, st = [], [], []
    for s in STRIDES:
        h, w = -(-H // s), -(-W // s)
        gy, gx = np.meshgrid(np.arange(h, dtype=np.float32) + 0.5, np.arange(w, dtype=np.float32) + 0.5, indexing='ij')
        ax.append(gx.ravel())
        ay.append(gy.ravel())
        st.append(np.full(h * w, s, np.float32))
    ax, ay, st = np.concatenate(ax), np.concatenate(ay), np.concatenate(st)
    lt_x, lt_y, rb_x, rb_y = dist
    x0, y0, x1, y1 = ax - lt_x, ay - lt_y, ax + rb_x, ay + rb_y
    box = np.stack(((x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0)) * st
    sc = np.concatenate(cls, axis=1)
    sc = 1 / (1 + np.exp(-sc))
    parts = [box.astype(np.float32), sc.astype(np.float32)]
    if coef is not None:
        parts.append(np.concatenate(coef, axis=1).astype(np.float32))
    return np.concatenate(parts)[None], (None if proto is None else proto[None])


class NcnnSession:
    """ncnn Vulkan net with the onnxruntime session interface subject.py uses"""

    def __init__(self, param, bin_, fp16=False, gpu=None, threads=1):
        import ncnn

        self._ncnn = ncnn
        if ncnn.get_gpu_count() < 1:
            raise RuntimeError('ncnn: no Vulkan GPU')
        net = ncnn.Net()
        o = net.opt
        o.use_vulkan_compute = True
        o.use_fp16_packed = o.use_fp16_storage = o.use_fp16_arithmetic = bool(fp16)
        o.use_bf16_storage = False
        o.num_threads = max(1, int(threads))
        if gpu is not None:
            net.set_vulkan_device(int(gpu))
        if net.load_param(str(param)) != 0 or net.load_model(str(bin_)) != 0:
            raise RuntimeError(f'ncnn: cannot load {param}')
        self._net = net
        self._seg = 'proto' in open(param).read().split()
        self.providers = ['ncnn-vulkan' + ('-fp16' if fp16 else '')]
        self.device = ncnn.get_gpu_info(ncnn.get_default_gpu_index() if gpu is None else int(gpu)).device_name()
        # one tiny run: shader compile / allocation errors show up here, not mid-backfill
        self.run(None, {'images': np.zeros((1, 3, 64, 64), np.float32)})

    def get_inputs(self):
        return [_Input()]

    def get_providers(self):
        return list(self.providers)

    def raw(self, x):
        """the raw head blobs for input x (1, 3, H, W): (dist, cls list, coef list or None, proto or None)"""
        ex = self._net.create_extractor()
        ex.input('in0', self._ncnn.Mat(np.ascontiguousarray(x[0], np.float32)))

        def get(b):
            r, m = ex.extract(b)
            if r != 0:
                raise RuntimeError(f'ncnn: extract {b} failed ({r})')
            return np.array(m)

        dist = get('dist').reshape(4, -1)
        cls = [get(f'cls{i}').reshape(80, -1) for i in range(3)]
        coef = [get(f'coef{i}').reshape(32, -1) for i in range(3)] if self._seg else None
        proto = get('proto') if self._seg else None
        return dist, cls, coef, proto

    def run(self, _names, feed):
        x = next(iter(feed.values()))
        o0, o1 = decode_raw(*self.raw(x), x.shape[2:])
        return [o0] if o1 is None else [o0, o1]


# ---- one GPU session shared by many worker processes -------------------------------------
# Each NcnnSession holds ~450 MiB of GPU memory (weights, activations; measured on the
# 860M: 222 MiB VRAM + 224 MiB GTT), and this iGPU has a 512 MiB VRAM carve-out. With
# many workers, the parent can serve its session to them over a local socket
# (serve_in_thread); a worker whose environment has MAGPIE_DET_SERVER connects to it
# (RemoteSession) instead of opening its own GPU session. Workers send the letterboxed
# input, the server runs the network, and the worker decodes the raw blobs itself.


class RemoteSession:
    """client of serve_in_thread() / serve_in_process(): the onnxruntime session interface, inference in the
    server. One connection, so one request at a time: run() holds a lock from the send to the reply, and threads
    of one process can share the session"""

    def __init__(self, address, authkey):
        import threading
        from multiprocessing.connection import Client

        self._lock = threading.Lock()
        self._conn = Client(address, family='AF_UNIX', authkey=authkey)
        self._conn.send(('hello', None))
        self.providers = list(self._conn.recv()) + ['shared']

    def get_inputs(self):
        return [_Input()]

    def get_providers(self):
        return list(self.providers)

    def run(self, _names, feed):
        x = np.ascontiguousarray(next(iter(feed.values())), np.float32)
        with self._lock:
            self._conn.send(('run', x))
            ok, r = self._conn.recv()
        if not ok:
            raise RuntimeError(f'det server: {r}')
        o0, o1 = decode_raw(*r, x.shape[2:])
        return [o0] if o1 is None else [o0, o1]


def _has_ncnn():
    import importlib.util

    return importlib.util.find_spec('ncnn') is not None


def serve_in_thread(sess):
    """serve NcnnSession sess to worker processes: starts a listener thread (daemon) and sets
    MAGPIE_DET_SERVER / MAGPIE_DET_AUTHKEY in os.environ, so worker processes created afterwards
    connect to it. Call it before the first process pool of the program: with the forkserver
    start method, workers get the environment the forkserver started with. Returns the
    address, or None (nothing served) when sess is not an NcnnSession or MAGPIE_DET_SHARE=0."""
    import secrets
    from multiprocessing.connection import Listener

    if not isinstance(sess, NcnnSession) or os.environ.get('MAGPIE_DET_SHARE', '1') == '0':
        return None
    if sys.platform == 'win32':  # no AF_UNIX listener in multiprocessing: each worker opens its own
        return None
    key = secrets.token_bytes(16)
    addr = _sock_path()
    _serve(sess, Listener(addr, family='AF_UNIX', authkey=key), _SERVED)
    os.environ['MAGPIE_DET_SERVER'] = addr
    os.environ['MAGPIE_DET_AUTHKEY'] = key.hex()
    return addr


def _sock_path():
    """a fresh socket path in a private temporary folder, removed when this process exits. An AF_UNIX path has at
    most 107 bytes on Linux and 103 on macOS: when the temporary folder (TMPDIR) is deeper than that allows, the
    folder goes to /tmp instead"""
    import atexit, shutil, tempfile

    d = tempfile.mkdtemp(prefix='magpiedet_')
    if len(os.fsencode(os.path.join(d, 'sock'))) > 100 and os.path.isdir('/tmp'):
        os.rmdir(d)
        d = tempfile.mkdtemp(prefix='magpiedet_', dir='/tmp')
    atexit.register(shutil.rmtree, d, True)
    return os.path.join(d, 'sock')


_SERVED = []  # this process's shared sessions: (listener, stop event) of serve_in_thread,
# (process, None) of serve_in_process; stop_serving() ends them


def stop_serving():
    """end every shared session this process serves (serve_in_thread's listener, serve_in_process's child)
    and forget MAGPIE_DET_SERVER / MAGPIE_DET_AUTHKEY, so the GPU model is freed once its clients are gone (the
    viewer's Neural networks switch). Worker processes still connected lose the server and fail their frame."""
    while _SERVED:
        obj, ev = _SERVED.pop()
        try:
            if ev is not None:
                ev.set()
                obj.close()
            else:
                obj.terminate()
                obj.join(5)
        except Exception:
            pass
    for k in ('MAGPIE_DET_SERVER', 'MAGPIE_DET_AUTHKEY'):
        os.environ.pop(k, None)


def _serve(sess, lst, served=None):
    """answer the clients of Listener lst with sess, one daemon thread per connection; with served (a list),
    append (lst, stop event) to it, so stop_serving() can end the listener"""
    import threading

    stop = threading.Event()
    if served is not None:
        served.append((lst, stop))

    def handle(conn):
        with conn:
            while True:
                try:
                    op, x = conn.recv()
                except (EOFError, OSError):
                    return
                if op == 'hello':
                    conn.send(sess.get_providers())
                    continue
                try:  # one extractor per request: ncnn runs them concurrently on one Net
                    conn.send((True, sess.raw(x)))
                except Exception as e:
                    conn.send((False, f'{type(e).__name__}: {e}'))

    def accept():
        while True:
            try:
                c = lst.accept()
            except Exception:
                if stop.is_set():
                    return
                continue
            threading.Thread(target=handle, args=(c,), daemon=True).start()

    threading.Thread(target=accept, daemon=True).start()


def serve_in_process(timeout=120, publish=True):
    """like serve_in_thread, but the GPU session lives in a child process that opens it itself
    (subject.session() with this process's environment). The ncnn Python binding holds the GIL
    during inference, so a server thread starves the other Python threads of its process
    (measured: a Python loop ran at 2 % of its speed with 8 requests in flight); a program that
    keeps doing Python work while its workers run the detector, such as the viewer, serves from
    a child instead. Sets MAGPIE_DET_SERVER / MAGPIE_DET_AUTHKEY; call it before the first process pool.
    Returns the child's providers list, or None when nothing is served (no ncnn GPU session,
    MAGPIE_DET_SHARE=0, Windows). The child is a daemon: it ends with this process, and it also
    exits on its own when this process is killed. publish=False leaves the environment alone and returns
    (providers, address, key) instead: the caller connects to that one child by itself (open_extra_gpu)"""
    import multiprocessing as mp, secrets

    if os.environ.get('MAGPIE_DET_SHARE', '1') == '0' or sys.platform == 'win32':
        return None
    key = secrets.token_bytes(16)
    addr = _sock_path()
    ctx = mp.get_context('spawn')  # not the forkserver: it would capture the environment too early
    rd, wr = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_serve_main, args=(addr, key, wr, os.getpid()), daemon=True, name='magpie-det-server')
    proc.start()
    wr.close()
    try:
        prov = rd.recv() if rd.poll(timeout) else None
    except EOFError:
        prov = None
    if not prov:
        if proc.is_alive():
            proc.terminate()
        return None
    _SERVED.append((proc, None))
    if not publish:
        return prov, addr, key
    os.environ['MAGPIE_DET_SERVER'] = addr
    os.environ['MAGPIE_DET_AUTHKEY'] = key.hex()
    return prov


def _serve_main(addr, key, ready, ppid):
    """serve_in_process's child: open the session, report its providers (None: no ncnn session), serve.
    It ignores SIGINT: Ctrl-C in a terminal reaches the whole process group, and this daemon ends with its parent"""
    import signal, time

    signal.signal(signal.SIGINT, signal.SIG_IGN)
    from multiprocessing.connection import Listener

    for k in ('MAGPIE_DET_SERVER', 'MAGPIE_DET_AUTHKEY'):
        os.environ.pop(k, None)  # this process is the server, not a client
    from field import subject

    sess = subject.session()
    if not isinstance(sess, NcnnSession):
        ready.send(None)
        return
    try:
        lst = Listener(addr, family='AF_UNIX', authkey=key)
    except OSError as e:
        print(f'det server: cannot listen on {addr} ({e}); the GPU session runs in the viewer process', file=sys.stderr)
        ready.send(None)
        return
    _serve(sess, lst)
    op = sess._net.opt
    print(
        f'det server: {",".join(sess.get_providers())} on {sess.device}, pid {os.getpid()}, mode '
        f'{os.environ.get("MAGPIE_DET_MODE") or "-"}, use_fp16_packed/storage/arithmetic '
        f'{int(op.use_fp16_packed)}/{int(op.use_fp16_storage)}/{int(op.use_fp16_arithmetic)}, '
        f'threads {op.num_threads}',
        file=sys.stderr,
        flush=True,
    )
    ready.send(sess.get_providers())
    ready.close()
    while os.getppid() == ppid:  # the parent is gone (killed): stop serving
        time.sleep(1)
    try:
        os.unlink(addr)
    except OSError:
        pass


# serve_child: open_gpu() hosts the ncnn session in a child process (serve_in_process) and returns a client of it.
# Set by a program that keeps doing Python work in other threads while the detector runs (the viewer): the ncnn
# binding holds the GIL for the whole inference, which would stop those threads. A child process starts with the
# default (False), so the server it runs opens its own session in-process.
serve_child = False


def extra_sessions():
    """how many detector sessions of one process may run at the same time: MAGPIE_DET_SESSIONS, 1 or 2 (default 2;
    1 keeps the single shared session). The second one is for the viewer's measuring threads during a burst track
    (subject._infer)"""
    v = (os.environ.get('MAGPIE_DET_SESSIONS') or '').strip()
    return 1 if v == '1' else 2


def open_extra_gpu():
    """a second client session on the same model, mode and precision, served by its own child process (the ncnn
    binding holds the GIL during inference, so a second connection to the first child would not run in parallel), or
    None: no ncnn GPU session (Windows, MAGPIE_DET_SHARE=0, no Vulkan GPU, spawn failed). The child is registered in
    _SERVED, so stop_serving() ends it with the first. It does not change MAGPIE_DET_SERVER"""
    try:
        r = serve_in_process(publish=False)
        if r is None:
            return None
        _, addr, key = r
        return RemoteSession(addr, key)
    except Exception:
        return None


def open_gpu(onnx_path):
    """a GPU session for onnx_path per MAGPIE_DET_BACKEND, or None: use onnxruntime (backend 'ort',
    ncnn not installed, no Vulkan GPU, no ncnn model files, or initialisation failed). With serve_child
    the session lives in a child process (serve_in_process) and this returns its client (RemoteSession),
    or a session of this process when the child cannot serve one (Windows, MAGPIE_DET_SHARE=0, no ncnn GPU)"""
    be = backend_name()
    if be == 'ort':
        return None
    srv = os.environ.get('MAGPIE_DET_SERVER')
    if serve_child and not srv and ncnn_model(onnx_path) is not None and _has_ncnn() and serve_in_process() is not None:
        srv = os.environ.get('MAGPIE_DET_SERVER')
    if srv and os.path.exists(srv):
        try:
            return RemoteSession(srv, bytes.fromhex(os.environ.get('MAGPIE_DET_AUTHKEY', '')))
        except Exception:
            pass  # server gone: open a session of our own

    def fail(why):
        if be == 'ncnn':  # asked for explicitly: say why it falls back
            print(f'det_backend: ncnn unavailable ({why}); using onnxruntime', file=sys.stderr)
        return None

    files = ncnn_model(onnx_path)
    if files is None:
        return fail(f'no {Path(onnx_path).with_suffix(".ncnn.param").name} / .bin (or MAGPIE_NCNN_MODEL)')
    try:
        import ncnn  # noqa: F401
    except ImportError:
        return fail('ncnn package not installed')
    gpu = os.environ.get('MAGPIE_NCNN_GPU')
    th = os.environ.get('MAGPIE_NCNN_THREADS', '1')
    try:
        return NcnnSession(
            *files,
            fp16=fp16_wanted(),
            gpu=int(gpu) if gpu and gpu.isdigit() else None,
            threads=int(th) if th.isdigit() else 1,
        )
    except Exception as e:
        return fail(f'{type(e).__name__}: {e}')
