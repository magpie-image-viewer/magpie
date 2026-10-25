#!/bin/sh
# Throwaway runner. Set MAGPIE_DATA, MAGPIE_RAWS, MAGPIE_CANON_CRXFAST, MAGPIE_SHARPLIB and MAGPIE_MODELS first
# (for example by sourcing a local env file); this script holds no local paths.
: "${MAGPIE_DATA:?}" "${MAGPIE_RAWS:?}" "${MAGPIE_SHARPLIB:?}"
REPO=$(cd "$(dirname "$0")/../.." && pwd)
exec taskset -c 0-3 "$REPO/.venv/bin/python" "$@"
