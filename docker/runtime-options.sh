# Sourced with an explicit internal FUSEKI_RUNTIME_ROLE (POSIX sh). Leave memory for TDB mmap, Lucene,
# GNU sort, the kernel and other JVMs during parallel input validation.
case "$FUSEKI_RUNTIME_ROLE" in
    build|serve|spatial-index|command) ;;
    *) echo 'Unknown internal resource role' >&2; exit 2 ;;
esac
cpu=$(nproc)
mem=$(awk '/^MemTotal:/ {print int($2/1024)}' /proc/meminfo)
if [ -r /sys/fs/cgroup/cpu.max ]; then
    read -r quota period < /sys/fs/cgroup/cpu.max
elif [ -r /sys/fs/cgroup/cpu/cpu.cfs_quota_us ]; then
    quota=$(cat /sys/fs/cgroup/cpu/cpu.cfs_quota_us)
    period=$(cat /sys/fs/cgroup/cpu/cpu.cfs_period_us)
else
    quota=max
fi
if [ "$quota" != max ] && [ "$quota" -gt 0 ]; then
    cores=$(( (quota + period - 1) / period ))
    [ "$cores" -ge "$cpu" ] || cpu=$cores
fi
for limit in /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory/memory.limit_in_bytes; do
    [ -r "$limit" ] || continue
    bytes=$(cat "$limit")
    [ "$bytes" != max ] || continue
    mib=$((bytes / 1048576))
    [ "$mib" -ge "$mem" ] || mem=$mib
done
heap=$((mem / 2))
# THREADS sizes only the loader. A value shared with (or meant for) build must
# never stop a server, shell or one-shot tool from starting.
if [ "$FUSEKI_RUNTIME_ROLE" = build ]; then
    workers=$cpu
    [ "$workers" -le 4 ] || workers=4
    # Don't fork more concurrent validators than we can give ~256 MiB of heap.
    while [ "$workers" -gt 1 ] && [ $((mem / 2 / workers)) -lt 256 ]; do workers=$((workers - 1)); done
    : "${THREADS:=$workers}"
    # Match bounded decimal strings before doing arithmetic (shell integers wrap).
    case "$THREADS" in
        [1-9]|[1-9][0-9]|1[0-9][0-9]|2[0-4][0-9]|25[0-6]) ;;
        *) echo 'THREADS must be an integer from 1 to 256' >&2; exit 2 ;;
    esac
    export THREADS
    heap=$((heap / THREADS)); cpu=$(( (cpu + THREADS - 1) / THREADS ))
fi
[ "$heap" -le 4096 ] || heap=4096
[ "$heap" -gt 0 ] || heap=1
defaults="-Xmx${heap}m -XX:ActiveProcessorCount=$cpu"
: "${JAVA_OPTS:=${JVM_ARGS:-$defaults}}"
: "${JVM_ARGS:=$JAVA_OPTS}"
export JAVA_OPTS JVM_ARGS
