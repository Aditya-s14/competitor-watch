#!/bin/sh
# Local alternative to the GitHub Action. Add to crontab with:
#   30 9 * * * /path/to/ZAP/run_daily.sh
cd "$(dirname "$0")" && python3 -m tracker run >> data/run.log 2>&1
