#!/bin/bash
# Round 9: sample one process from /proc once a second until it exits.
#   proc_sampler.sh PID      (PID from `safe-proc list <tag>` on this node; no -f lookup)
# Line: epoch, VmRSS kB, utime+stime ticks, threads, fds.  Liveness by /proc, no signals.
p=$1
[ -n "$p" ] && [ -d /proc/$p ] || { echo "no process $p" >&2; exit 1; }
echo "# pid $p on $(hostname -s): $(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | cut -c1-160)" >&2
while [ -d /proc/$p ]; do
  echo "$(date +%s.%N) $(awk '/VmRSS/{print $2}' /proc/$p/status 2>/dev/null) $(awk '{print $14+$15}' /proc/$p/stat 2>/dev/null) $(awk '/^Threads/{print $2}' /proc/$p/status 2>/dev/null) $(ls /proc/$p/fd 2>/dev/null | wc -l)"
  sleep 1
done
