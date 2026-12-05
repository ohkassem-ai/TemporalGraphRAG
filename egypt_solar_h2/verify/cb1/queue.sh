#!/bin/bash
# Run CB1 cases and stress jobs one process each, keeping at most MAX solver processes busy on the machine.
# usage: verify/cb1/queue.sh MAX item...   (item = case:NAME | stress:JOB | stress:ALL | regress)
cd "$(dirname "$0")/../.." || exit 1
MAX=$1; shift
# a solver at >= 10 % CPU in top's second sample counts as busy: under oversubscription every solver shows a share
# (4 cores, 8 solvers: 50 % each), while idle pool parents show 0
busy() { top -b -n 2 -d 2 | awk '/^top -/{n++} n==2 && $12=="python3" && $9+0>=10 {c++} END{print c+0}'; }
log() { echo "$(date +%H:%M:%S) $*" >> results/run_cb1_queue.log; }
expand() {
  for it in "$@"; do
    if [ "$it" = "stress:ALL" ]; then python3 -B verify/cb1/stress.py --list | sed 's/^/stress:/'; else echo "$it"; fi
  done
}
for it in "$@"; do
  for item in $(expand "$it"); do
    while [ "$(busy)" -ge "$MAX" ]; do sleep 60; done
    case $item in
      case:*) n=${item#case:}
        if [ -f "results/cases/$n.json" ]; then log "skip $n"; continue; fi
        log "start $n"; nohup python3 -B run_study.py only "$n" --workers 1 >> results/run_cb1_q.log 2>&1 & ;;
      stress:*) j=${item#stress:}
        if [ -f "verify/cb1/stress/$j.json" ]; then log "skip $j"; continue; fi
        log "start stress $j"; nohup python3 -B verify/cb1/stress.py --only "$j" --workers 1 >> results/run_cb1_stress.log 2>&1 & ;;
      futest) log "start fu_test"; nohup python3 -B verify/cb1/fu_test.py >> results/run_cb1_futest.log 2>&1 & ;;
      regress) log "start regress"; nohup python3 -B verify/cb1/regress.py >> results/run_cb1_regress.log 2>&1 & ;;
    esac
    sleep 90
  done
done
wait
log "queue done"
