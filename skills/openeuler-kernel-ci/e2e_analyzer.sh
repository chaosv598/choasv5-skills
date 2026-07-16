#!/bin/bash
TOKEN="your-gitcode-token-here"
REPO="$1"
REPO_NAME=$(basename "$REPO")

echo "=== $REPO: Fetching merged PRs ==="
PRS=$(curl -s "https://api.gitcode.com/api/v5/repos/${REPO}/pulls?state=merged&sort=created&direction=desc&per_page=30&access_token=${TOKEN}")
PR_COUNT=$(echo "$PRS" | python3 -c "import json,sys; d=json.load(sys.stdin); print(len(d) if isinstance(d,list) else 0)")
echo "Got $PR_COUNT PRs"

RESULTS="["
COUNT=0

for num in $(echo "$PRS" | python3 -c "import json,sys; d=json.load(sys.stdin); [print(x['number']) for x in (d if isinstance(d,list) else [])[:30]]"); do
    COUNT=$((COUNT + 1))
    echo -n "  [$COUNT/30] PR #$num ... "
    
    COMMENTS=$(curl -s "https://api.gitcode.com/api/v5/repos/${REPO}/pulls/${num}/comments?per_page=50&access_token=${TOKEN}")
    
    RESULT=$(echo "$COMMENTS" | python3 -c "
import json, sys
from datetime import datetime

try:
    comments = json.load(sys.stdin)
except:
    print('PARSE_ERROR')
    sys.exit(0)

if not isinstance(comments, list):
    print('NOT_LIST')
    sys.exit(0)

# Collect ALL gate starts and ALL build results
gate_starts = []
build_results = []

for c in comments:
    if c.get('user', {}).get('login') != 'openeuler-ci-bot':
        continue
    body = c.get('body', '') or ''
    created = c.get('created_at', '')
    
    # Gate start
    if '门禁正在运行' in body:
        gate_starts.append(created)
    
    # Build result: SUCCESS/WARNING in check results
    if ('check_' in body.lower() or 'check_build' in body.lower() or 'check_sca' in body.lower() or 'check_code' in body.lower() or 'check_package' in body.lower()) and ('SUCCESS' in body or 'WARNING' in body or 'FAIL' in body):
        build_results.append(created)

# Use the LAST gate cycle (handles /retest)
# Pair: find the last gate_start that has a build_result AFTER it
if gate_starts and build_results:
    # Match last gate_start with first build_result after it
    last_start = None
    last_end = None
    
    for gs in reversed(gate_starts):
        gs_dt = datetime.fromisoformat(gs)
        # Find first build result after this gate start
        for br in build_results:
            br_dt = datetime.fromisoformat(br)
            diff = (br_dt - gs_dt).total_seconds() / 60
            if 0 < diff < 1000:  # reasonable range
                last_start = gs
                last_end = br
                break
        if last_start:
            break
    
    if last_start and last_end:
        s = datetime.fromisoformat(last_start)
        e = datetime.fromisoformat(last_end)
        diff = (e - s).total_seconds() / 60
        
        if diff < 1:
            print(f'ANOMALY_SHORT:{diff:.1f}')
        elif diff > 500:
            print(f'ANOMALY_LONG:{diff:.1f} (starts:{len(gate_starts)} results:{len(build_results)})')
        else:
            print(f'OK:{diff:.1f}:{last_start}:{last_end}')
    else:
        print(f'NO_MATCH (starts:{len(gate_starts)} results:{len(build_results)})')
elif gate_starts:
    print(f'NO_RESULTS (starts:{len(gate_starts)})')
else:
    print('NO_GATE_START')
")
    
    echo "$RESULT"
    
    case "$RESULT" in
        OK:*)
            DIFF=$(echo "$RESULT" | cut -d: -f2)
            START=$(echo "$RESULT" | cut -d: -f3)
            END=$(echo "$RESULT" | cut -d: -f4)
            RESULTS="${RESULTS}{\"pr\":$num,\"e2e_min\":$DIFF,\"start\":\"$START\",\"end\":\"$END\"},"
            ;;
    esac
    
    sleep 0.3
done

RESULTS="${RESULTS%,}]"
echo "{\"results\":$RESULTS}" > "/tmp/${REPO_NAME}_e2e.json"
echo "Saved to /tmp/${REPO_NAME}_e2e.json"
