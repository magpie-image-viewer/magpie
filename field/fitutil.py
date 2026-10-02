# SPDX-License-Identifier: GPL-3.0-or-later
"""Least-squares helpers that cannot kill the process.

np.polyfit divides each column of its design matrix by the column norm. When every x value is the same (a burst
whose frames carry one timestamp), the zero column gives NaN, LAPACK reports an illegal value through xerbla and
the whole process exits, so no try/except can catch it. slope() checks the input first.
"""

import math

import numpy as np


def slope(x, y):
    """slope of the least-squares line of y on x, or NaN with fewer than 2 points, a non-finite value or no spread in x"""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    if x.size < 2 or x.size != y.size or not (np.isfinite(x).all() and np.isfinite(y).all()) or np.ptp(x) == 0:
        return math.nan
    return float(np.polyfit(x, y, 1)[0])
