# SPDX-License-Identifier: GPL-3.0-or-later
"""The CPUs this process may run on, for sizing worker pools.

os.cpu_count() counts every CPU of the machine, also those outside the process's affinity mask (taskset, a cgroup
cpuset on Linux; a CPU-time quota is not counted). usable() counts the CPUs the process may use: os.process_cpu_count()
on Python 3.13 and later (which also honours PYTHON_CPU_COUNT), else the affinity mask where the OS has one
(Linux), else os.cpu_count()."""

import os


def usable():
    """-> the number of CPUs this process may run on (at least 1)"""
    f = getattr(os, 'process_cpu_count', None)
    if f is not None:
        n = f()
    elif hasattr(os, 'sched_getaffinity'):
        try:
            n = len(os.sched_getaffinity(0))
        except OSError:
            n = os.cpu_count()
    else:
        n = os.cpu_count()
    return max(1, n or 1)
