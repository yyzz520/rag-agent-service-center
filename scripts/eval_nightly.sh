#!/usr/bin/env bash
# 定时评测入口：cron 调用；日志落 logs/eval-suite-YYYY-MM-DD.log
# 失败时若配置 EVAL_ALERT_WEBHOOK，会 POST 一条 JSON（企微/钉钉/自建均可）。
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1
mkdir -p logs

LOG="logs/eval-suite-$(date +%F).log"
TOKEN="${EVAL_ALERT_WEBHOOK:-}"

{
  echo "[$(date -Is)] eval-suite start (cwd=$ROOT)"
} >>"$LOG"

EVAL_ARGS="${EVAL_ARGS:---with-llm --gate}"
read -r -a args <<< "$EVAL_ARGS"

if .venv/bin/python scripts/eval_suite.py "${args[@]}" >>"$LOG" 2>&1; then
  status=0
else
  status=$?
fi
echo "[$(date -Is)] eval-suite exit=$status" >>"$LOG"

if [ "$status" -ne 0 ] && [ -n "$TOKEN" ]; then
  summary="$(tail -n 40 "$LOG" | tr '\n' ' ' | cut -c1-1800)"
  curl -sS -m 10 -X POST "$TOKEN" \
    -H "Content-Type: application/json" \
    -d "{\"msgtype\":\"text\",\"text\":{\"content\":\"eval-suite 失败 (exit=$status): $summary\"}}" \
    >/dev/null 2>&1 || true
fi

exit "$status"
