#!/bin/zsh
# Coverage run v4: EU queue (FACT_WORKERS=1 fact worker + 1 text worker; 2 queue workers in total), full US SEC coverage, enrichment, listing status.
# Disk guard: every step stops below MIN_FREE_GB (default 8); the monitor also stops all workers below it.
#   zsh tools/coverage_run.sh            # start everything in the background, logs in data/coverage/
#   zsh tools/coverage_run.sh stop       # stop all workers started by this script
set -u
cd "$(dirname "$0")/.."
PY=(nice -n 10 .venv/bin/python)  # low priority: the dev servers and Docker stay responsive
LOG=data/coverage
mkdir -p $LOG
export MIN_FREE_GB=${MIN_FREE_GB:-8}
PIDS=$LOG/pids

if [[ "${1:-}" == "stop" ]]; then
  [[ -f $PIDS ]] && while read p; do kill $p 2>/dev/null; pkill -P $p 2>/dev/null; done < $PIDS
  rm -f $PIDS; echo stopped; exit 0
fi
: > $PIDS

# EU: facts first for every latest annual report (1 worker by default; Docker crashed under load on 2026-11-07), text for the top ~2,500 issuers (1 worker)
for i in $(seq 1 ${FACT_WORKERS:-1}); do
  nohup "${PY[@]}" -m app.queue run --kind extract_facts --limit 100000 --min-free-gb $MIN_FREE_GB >> $LOG/eu-facts-$i.log 2>&1 &
  echo $! >> $PIDS
done
nohup "${PY[@]}" -m app.queue run --kind fetch_text --limit 2500 --min-free-gb $MIN_FREE_GB >> $LOG/eu-text.log 2>&1 &
echo $! >> $PIDS

# US: one SEC process at a time (fair access <= 5 req/s): all listed issuers, then text for the top 1,500
nohup zsh -c "
  $PY[*] -m app.ingest_edgar companies && $PY[*] -m app.ingest_edgar rank &&
  $PY[*] -m app.ingest_edgar submissions --top 0 --resume &&
  $PY[*] -m app.industry && $PY[*] -m app.oics &&
  $PY[*] -m app.ingest_edgar facts --top 0 --resume &&
  $PY[*] -m app.scores &&
  $PY[*] -m app.ingest_edgar text --enqueue 1500 --limit 1500 &&
  $PY[*] -m app.listing
" >> $LOG/us.log 2>&1 &
echo $! >> $PIDS

# embeddings: every 20 min, only if no other app.embed is running (one embedder at a time keeps the load bearable)
nohup zsh -c "while true; do pgrep -f '^[^ ]*[Pp]ython[^ ]* -m app[.]embed' >/dev/null || $PY[*] -m app.embed; sleep 1200; done" >> $LOG/embed.log 2>&1 &
echo $! >> $PIDS

# monitor: disk + queue every 5 minutes; stops all workers below MIN_FREE_GB
nohup zsh -c "
  while true; do
    free=\$(df -g . | awk 'NR==2{print \$4}')
    echo \"\$(date '+%F %T') free=\${free}GB\"; $PY[*] -m app.queue status
    if (( free < $MIN_FREE_GB )); then echo 'disk below limit: stopping workers'; zsh tools/coverage_run.sh stop; exit 0; fi
    sleep 300
  done
" >> $LOG/monitor.log 2>&1 &
echo $! >> $PIDS
echo "started: $(wc -l < $PIDS) processes, logs in $LOG/"
