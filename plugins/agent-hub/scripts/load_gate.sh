#!/bin/sh
# load_gate.sh: exit 1 when the machine is too busy to start another agent (1-min load > 12, or free pages < 3000).
# LOAD_GATE_LOAD / LOAD_GATE_FREE_PAGES override the probes (tests only).
load="${LOAD_GATE_LOAD:-$(uptime | sed -n 's/.*load averages*: *\([0-9.]*\).*/\1/p')}"
pages="${LOAD_GATE_FREE_PAGES:-$(vm_stat 2>/dev/null | sed -n 's/^Pages free: *\([0-9]*\)\..*/\1/p')}"
busy=0
if [ -n "$load" ] && awk -v l="$load" 'BEGIN{exit !(l+0 > 12)}'; then echo "load_gate: 1-min load $load > 12" >&2; busy=1; fi
if [ -n "$pages" ] && [ "$pages" -lt 3000 ]; then echo "load_gate: free pages $pages < 3000" >&2; busy=1; fi
exit $busy
