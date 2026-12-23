#!/bin/bash
# Run only inside a disposable two-vCPU stress guest, from its results directory.
set -eu
[[ ${TIMERLAB_SHOTS_ONLY:-} == 1 ]] || exit 2
profile=
for arg in $(cat /proc/cmdline); do
    case $arg in lab.stress=*) profile=${arg#*=} ;; esac
done
worker=/opt/lab/stress-worker
sha256sum "$worker" > stress-worker.sha256
pid=
cleanup() {
    if [[ -n $pid ]]; then
        kill -TERM "$pid" 2>/dev/null || true
        wait "$pid" || true
    fi
}
trap cleanup EXIT
case $profile in
    idle) ;;
    cpu|memory|io)
        "$worker" "$profile" /run/stress-ready stress-work.txt >&2 &
        pid=$!
        for ((i=0; i<200; ++i)); do
            [[ -e /run/stress-ready ]] && break
            kill -0 "$pid" || exit 2
            sleep 0.05
        done
        [[ -e /run/stress-ready ]] || exit 2
        ;;
    *) exit 2 ;;
esac
sleep 1
read -r start _ < /proc/uptime
rc=0
/opt/lab/oneshot-traced || rc=$?
read -r end _ < /proc/uptime
if [[ -n $pid ]]; then
    kill -TERM "$pid" || exit 2
    wait "$pid" || exit 2
    pid=
fi
printf '%s %s %s\n' "$profile" "$start" "$end" > stress-window.txt
exit "$rc"
