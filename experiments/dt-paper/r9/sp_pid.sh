#!/bin/bash
# Round 9: pid of the process in safe-proc session TAG (on this node) whose command
# line contains PATTERN, skipping Dragon launchers, bash wrappers and timeout
# (pitfall 10).  For samplers and py-spy only: never feed it to a signal.
#   sp_pid.sh TAG PATTERN        (needs SAFE_PROC_STATE and SP in the environment)
${SP:-/pscratch/sd/m/merzky/dots-340d4f0/bin/safe-proc} list "$1" 2>/dev/null \
  | awk '$1 ~ /^[0-9]+$/ && $2 == "pgid"' | grep -F -- "$2" \
  | grep -v -e '/dragon -s' -e ' dragon -s' -e 'bash -c' -e 'timeout ' | head -1 | awk '{print $1}'
