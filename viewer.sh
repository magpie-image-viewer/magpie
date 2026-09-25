#!/usr/bin/env bash
# Start, stop or check the AF viewer (af_viewer.py) in the background.
#
#   ./viewer.sh start [ROOT ...] [-- VIEWER_OPTIONS]   start (default roots below when none are given)
#   ./viewer.sh stop                                   stop it (SIGTERM: pools shut down, journal flushed)
#   ./viewer.sh restart [ROOT ...] [-- VIEWER_OPTIONS]
#   ./viewer.sh status                                 PID, URL and the last log lines
#   ./viewer.sh fg [ROOT ...] [-- VIEWER_OPTIONS]      run in the foreground (Ctrl-C stops it)
#   ./viewer.sh log                                    follow the log
#
# Options after "--" go to af_viewer.py, for example: ./viewer.sh start -- --det-mode exact -j 8
#   or: ./viewer.sh restart -- --box-backend numpy --detector off   (box features in numpy, box-only bands)
#
# Environment (af_viewer.py's own variables, such as R52_BOX_BACKEND, R52_DETECTOR and R52_DET_MODE, pass through):
#   R52_PY      Python to run the viewer with. Default: the first that exists of
#               $SSD/_venv_gpu (ncnn GPU detector), $SSD/_venv_det (CPU detector), python3 (no detector pass).
#   R52_SSD     the SSD folder with the venvs (default below).
#   R52_PORT    port (default 8052);  R52_HOST  bind address (default 0.0.0.0 = whole LAN; 127.0.0.1 = local only).
#   R52_STATE   the viewer's state folder (default field/_viewer in the repository); the PID file and the log go there.
#
# Linux and macOS only; on Windows run af_viewer.py directly (docs/viewer/USER-GUIDE.md).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SSD="${R52_SSD:-$R52_DATA}"
PORT="${R52_PORT:-8052}"
HOST="${R52_HOST:-0.0.0.0}"
STATE="${R52_STATE:-$REPO/field/_viewer}"
PIDFILE="$STATE/viewer.pid"
LOG="$STATE/viewer.log"

# the roots browsed when none are given on the command line (missing ones are skipped with a note)
DEFAULT_ROOTS=(
    $R52_BATCHES/rate_fa4
    $R52_RAWS/park1
    $R52_DATA/field0925
)

pick_python() {
    if [[ -n "${R52_PY:-}" ]]; then echo "$R52_PY"; return; fi
    for p in "$SSD/_venv_gpu/bin/python" "$SSD/_venv_det/bin/python"; do
        if [[ -x "$p" ]]; then echo "$p"; return; fi
    done
    command -v python3
}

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

# split "ROOT ... -- OPTIONS" into ROOTS and OPTS
parse_args() {
    ROOTS=(); OPTS=()
    while [[ $# -gt 0 ]]; do
        if [[ "$1" == "--" ]]; then shift; OPTS=("$@"); break; fi
        ROOTS+=("$1"); shift
    done
    if [[ ${#ROOTS[@]} -eq 0 ]]; then
        for r in "${DEFAULT_ROOTS[@]}"; do
            if [[ -d "$r" ]]; then ROOTS+=("$r"); else echo "skipping missing root: $r" >&2; fi
        done
    fi
    if [[ ${#ROOTS[@]} -eq 0 ]]; then echo "no root folder to browse" >&2; exit 1; fi
    if [[ "$STATE" != "$REPO/field/_viewer" ]]; then OPTS=(--state-dir "$STATE" "${OPTS[@]}"); fi
}

cmd_line() {
    PY="$(pick_python)"
    CMD=("$PY" "$REPO/af_viewer.py" "${ROOTS[@]}" --port "$PORT" --host "$HOST" "${OPTS[@]}")
}

start() {
    if pid="$(running_pid)"; then echo "already running: PID $pid (./viewer.sh restart to restart)"; exit 0; fi
    parse_args "$@"
    cmd_line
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
        if tail -n 30 "$LOG" | grep -q '^AF viewer: '; then break; fi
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
        grep -E '^(detector pass|AF viewer):' "$LOG" | tail -n 2 || true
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
    fg)      shift; parse_args "$@"; cmd_line; cd "$REPO"; exec "${CMD[@]}" ;;
    log)     exec tail -n 50 -f "$LOG" ;;
    *)       sed -n '2,21p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
