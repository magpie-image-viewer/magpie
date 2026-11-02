# SPDX-License-Identifier: GPL-3.0-or-later
"""File extensions for folder discovery, kept separate from the formats the runtime can decode."""

SUPPORTED_RAW = ('.cr3', '.orf')
JPEG = ('.jpg', '.jpeg')
RAW = tuple(
    sorted(
        set(SUPPORTED_RAW)
        | {
            '.3fr',
            '.arw',
            '.bay',
            '.cap',
            '.cr2',
            '.crw',
            '.dcr',
            '.dcs',
            '.dng',
            '.drf',
            '.eip',
            '.erf',
            '.fff',
            '.gpr',
            '.iiq',
            '.k25',
            '.kdc',
            '.mdc',
            '.mef',
            '.mos',
            '.mrw',
            '.nef',
            '.nrw',
            '.pef',
            '.ptx',
            '.pxn',
            '.raf',
            '.raw',
            '.rw2',
            '.rwl',
            '.sr2',
            '.srf',
            '.srw',
            '.x3f',
        }
    )
)
