#!/bin/sh
# vramtop collector: prints one raw sample per interval, forever.
#
# The app prepends "interval=N" and pipes this file into `sh`, either locally
# or on the far side of ssh. It needs only sh, cat, sleep and ps; nvidia-smi is
# used when present. Values are raw: the app derives CPU usage from the
# /proc/stat counters of two consecutive samples.

[ -r /proc/stat ] || { echo "@@NOPROC"; exit 0; }

LC_NUMERIC=C
export LC_NUMERIC
unset COLUMNS

sleep_pid=
trap '[ -n "$sleep_pid" ] && kill "$sleep_pid" 2>/dev/null; exit 0' INT TERM HUP

smi=
command -v nvidia-smi >/dev/null 2>&1 && smi=1

ps_wide=
ps -ww -o pid= -p $$ >/dev/null 2>&1 && ps_wide=-ww

while :; do
    # When ssh goes away stdout is closed. Leave then, even if SIGPIPE is
    # ignored, so that no loop stays behind on the server.
    echo "@@BEGIN" || exit 0
    echo "@@STAT"
    while read -r line; do
        case $line in cpu*) echo "$line" ;; *) break ;; esac
    done </proc/stat
    echo "@@LOADAVG"
    cat /proc/loadavg
    echo "@@UPTIME"
    cat /proc/uptime
    echo "@@MEMINFO"
    while read -r key value _; do
        case $key in MemTotal: | MemAvailable:) echo "$key $value" ;; esac
    done </proc/meminfo
    if [ -n "$smi" ]; then
        echo "@@GPU"
        nvidia-smi --query-gpu=index,uuid,name,utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw \
            --format=csv,noheader,nounits </dev/null 2>/dev/null
        echo "@@GPUPROC"
        nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory \
            --format=csv,noheader,nounits </dev/null 2>/dev/null |
            while IFS=', ' read -r uuid pid mem; do
                case $pid in '' | *[!0-9]*) continue ;; esac
                # shellcheck disable=SC2086
                ps $ps_wide -o user=,etime=,args= -p "$pid" 2>/dev/null | {
                    user=
                    etime=
                    args=
                    read -r user etime args
                    printf '%s, %s, %s, %s, %s, %s\n' "$uuid" "$pid" "$mem" "$user" "$etime" "$args"
                }
            done
    fi
    echo "@@END" || exit 0
    sleep "${interval:-2}" &
    sleep_pid=$!
    wait "$sleep_pid" 2>/dev/null
    sleep_pid=
done
