#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Start, stop or check the Magpie viewer (af_viewer.py) in the background.
#
#   ./viewer.sh start [ROOT ...] [LAUNCH_OPTIONS] [-- VIEWER_OPTIONS]   set up and start in the background
#   ./viewer.sh stop                                   stop it (SIGTERM: pools shut down, journal flushed)
#   ./viewer.sh restart [ROOT ...] [LAUNCH_OPTIONS] [-- VIEWER_OPTIONS]
#   ./viewer.sh status                                 PID, URL and the last log lines
#   ./viewer.sh fg [ROOT ...] [LAUNCH_OPTIONS] [-- VIEWER_OPTIONS]      same as python3 launch.py (foreground)
#   ./viewer.sh log                                    follow the log
#
# start and fg run launch.py first. It picks or creates the Python environment, builds the compiled
# parts, checks the detector and chooses the best backends (python3 launch.py --help lists
# LAUNCH_OPTIONS, such as --no-build, --lan and --port). Roots default to MAGPIE_ROOTS, else MAGPIE_RAWS,
# else the folders opened last time; with none, the page asks for a folder.
#
# Options after "--" go to af_viewer.py, for example: ./viewer.sh start -- --det-mode exact -j 8
#   or: ./viewer.sh restart -- --box-backend numpy --detector off   (box features in numpy, box-only bands)
#
# Environment: launch.py reads MAGPIE_PY, MAGPIE_DATA, MAGPIE_ROOTS, MAGPIE_RAWS, MAGPIE_PORT, MAGPIE_HOST (default 127.0.0.1,
# this computer only; 0.0.0.0 or --lan serves the whole network) and MAGPIE_STATE (default field/_viewer; the
# PID file and the log go there). af_viewer.py's own variables, such as MAGPIE_DETECTOR, pass through.
# LAUNCH_PY is the Python that runs launch.py itself (default python3).
#
# Linux and macOS only; on Windows run python launch.py (docs/getting-started/WINDOWS.md).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE="${MAGPIE_STATE:-$REPO/field/_viewer}"
PIDFILE="$STATE/viewer.pid"
LOG="$STATE/viewer.log"
CMDFILE="$STATE/viewer.cmd"
LAUNCH_PY="${LAUNCH_PY:-$(command -v python3 || command -v python || true)}"
if [[ -z "$LAUNCH_PY" ]]; then
    echo "no Python found to run launch.py: install python3 or set LAUNCH_PY" >&2
    exit 1
fi

running_pid() {
    [[ -f "$PIDFILE" ]] || return 1
    local pid
    pid="$(cat "$PIDFILE")"
    # the PID must still be an af_viewer.py process (a stale file may name a reused PID)
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null && tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null | grep -q af_viewer.py; then
        echo "$pid"
        return 0
    fi
    return 1
}

start() {
    if pid="$(running_pid)"; then echo "already running: PID $pid (./viewer.sh restart to restart)"; exit 0; fi
    # launch.py sets everything up and writes the viewer's command (NUL-separated) instead of starting it
    rm -f "$CMDFILE"
    "$LAUNCH_PY" "$REPO/launch.py" --command-file "$CMDFILE" "$@"
    [[ -s "$CMDFILE" ]] || exit 0          # --check-only: nothing to start
    CMD=()
    while IFS= read -r -d '' arg; do CMD+=("$arg"); done < "$CMDFILE"
    rm -f "$CMDFILE"
    mkdir -p "$STATE"
    echo "=== $(date '+%F %T') ${CMD[*]}" >> "$LOG"
    cd "$REPO"
    nohup "${CMD[@]}" >> "$LOG" 2>&1 < /dev/null &
    echo $! > "$PIDFILE"
    # wait until it prints its URL (the detector probe and the seed caches take a few seconds)
    for _ in $(seq 1 60); do
        if ! kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
            echo "the viewer exited; last log lines:" >&2; tail -n 20 "$LOG" >&2; rm -f "$PIDFILE"; exit 1
        fi
        if tail -n 30 "$LOG" | grep -q '^Magpie: '; then break; fi
        sleep 0.5
    done
    status
}

stop() {
    local pid
    if ! pid="$(running_pid)"; then echo "not running"; rm -f "$PIDFILE"; return 0; fi
    kill -TERM "$pid"
    for _ in $(seq 1 40); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.25
    done
    if kill -0 "$pid" 2>/dev/null; then
        echo "PID $pid did not stop within 10 s; stop it by hand: kill $pid" >&2
        return 1
    fi
    rm -f "$PIDFILE"
    echo "stopped PID $pid"
}

status() {
    local pid
    if pid="$(running_pid)"; then
        echo "running: PID $pid, python $(tr '\0' '\n' < "/proc/$pid/cmdline" | head -n 1)"
        grep -E '^(detector pass|Magpie):' "$LOG" | tail -n 2 || true
        echo "log: $LOG"
    else
        echo "not running"
        [[ -f "$LOG" ]] && { echo "last log lines ($LOG):"; tail -n 5 "$LOG"; }
    fi
}

case "${1:-}" in
    start)   shift; start "$@" ;;
    stop)    stop ;;
    restart) shift; stop; start "$@" ;;
    status)  status ;;
    fg)      shift; exec "$LAUNCH_PY" "$REPO/launch.py" "$@" ;;
    log)     exec tail -n 50 -f "$LOG" ;;
    *)       sed -n '3,24p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
