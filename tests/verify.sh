#!/bin/sh
# Ground truth for realm-elastic-logs: both views by name, their figures reconciled exactly
# against Elasticsearch's own _count, asked with the same filters the realm's searches use.
#
#   APPLIANCE=http://127.0.0.1:11043 AUTH=user:pass SERVICE=petclinic \
#   LOGS_ES_URL=https://logs.example.com:9200 LOGS_ES_API_KEY=... (or LOGS_ES_USERNAME/LOGS_ES_PASSWORD) \
#   sh tests/verify.sh
#
# The windows are relative (now-1h, now-24h, now-7d), so a figure is read from the store
# immediately before the view that reports it; a service still logging can move a count by the
# events that arrive between the two reads, which is reported, not hidden.
# The last line on success is exactly `ALL CHECKS PASS`; any drift exits nonzero.
set -e
cd "$(dirname "$0")/.."
exec python3 tests/verify.py "$@"
