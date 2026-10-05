# SPDX-License-Identifier: GPL-3.0-or-later
"""ctypes mirrors of imgcore's C types (imgcore/imgcore.h), shared by the sharplib and crxfast bindings.

An IcImage is a view of a numpy array: keep the array alive while the library uses the view (view() returns it as the
second value for that reason). Strides are in elements. Boxes are half-open.
"""

import ctypes as C

import numpy as np

IC_OK = 0
IC_E_ARG, IC_E_NOMEM, IC_E_SMALL, IC_E_IO, IC_E_FORMAT, IC_E_DECODE, IC_E_INTERNAL = -1, -2, -3, -4, -5, -6, -7
STATUS_NAMES = {
    0: 'ok',
    -1: 'bad argument',
    -2: 'out of memory',
    -3: 'input too small',
    -4: 'I/O error',
    -5: 'bad format',
    -6: 'decode error',
    -7: 'internal error',
}

IC_U8, IC_U16, IC_F32 = 1, 2, 3
IC_GREY, IC_RGB8, IC_CFA_RGGB = 1, 2, 3
_PIXEL = {np.dtype(np.uint8): IC_U8, np.dtype(np.uint16): IC_U16, np.dtype(np.float32): IC_F32}


class IcImage(C.Structure):
    _fields_ = [
        ('data', C.c_void_p),
        ('width', C.c_int32),
        ('height', C.c_int32),
        ('stride', C.c_ssize_t),
        ('pixel', C.c_int32),
        ('layout', C.c_int32),
    ]


class IcBox(C.Structure):
    _fields_ = [('x0', C.c_int32), ('y0', C.c_int32), ('x1', C.c_int32), ('y1', C.c_int32)]


class ImgError(RuntimeError):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


def view(arr, layout=None):
    """numpy array (2-D grey or CFA, or H x W x 3 uint8 RGB) -> (IcImage, arr). The rows may be strided; the pixels
    within a row must be contiguous."""
    a = np.asarray(arr)
    pixel = _PIXEL.get(a.dtype)
    if pixel is None:
        raise TypeError(f'imgapi.view: unsupported dtype {a.dtype}')
    if a.ndim == 3:
        if a.shape[2] != 3 or a.dtype != np.uint8 or a.strides[1] != 3 or a.strides[2] != 1:
            raise ValueError('imgapi.view: RGB needs H x W x 3 uint8 with contiguous pixels')
        lay, stride = IC_RGB8, a.strides[0]
    elif a.ndim == 2:
        if a.strides[1] != a.itemsize:
            raise ValueError('imgapi.view: pixels within a row must be contiguous')
        lay, stride = (layout or IC_GREY), a.strides[0] // a.itemsize
    else:
        raise ValueError(f'imgapi.view: expected 2 or 3 dimensions, got {a.ndim}')
    im = IcImage(a.ctypes.data, a.shape[1], a.shape[0], stride, pixel, lay)
    return im, a


def box(x0, y0, x1, y1):
    return IcBox(int(x0), int(y0), int(x1), int(y1))


def box_of(seq):
    return box(*seq[:4])


def last_error(lib, prefix):
    f = getattr(lib, f'{prefix}_last_error')
    f.restype = C.c_char_p
    return (f() or b'').decode('utf-8', 'replace')


def check(lib, prefix, status, what):
    """raise ImgError when a call returned a non-zero status"""
    if status != IC_OK:
        msg = last_error(lib, prefix) or STATUS_NAMES.get(status, f'status {status}')
        raise ImgError(status, f'{what}: {msg}')


def check_struct(lib, prefix, struct_id, cls):
    """the library's size of a public struct must match the ctypes mirror"""
    f = getattr(lib, f'{prefix}_struct_size')
    f.restype = C.c_size_t
    f.argtypes = [C.c_int32]
    have, want = f(struct_id), C.sizeof(cls)
    if have != want:
        raise ImgError(IC_E_ARG, f'{prefix} struct {cls.__name__}: library size {have}, binding size {want}')
