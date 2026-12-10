#!/usr/bin/env bash
# Run 2 (Claude 10/12): adds result_tool.py init/check, observe.py --out, M4 no-stack rule.
# Claude 10/12: rerun M4 (10 cases) and M5 (6 cases) with the fixed M4 script path
# and runner prompt; cases Codex skipped go first. Waits for the earlier
# VS Code Codex run so both do not share the single Colab GPU.
set -uo pipefail
umask 077
run_dir=/home/vantai/inseclab/m4m5_work/runs/20261210_claude_run2
repo=/home/vantai/inseclab/cook-skills-for-research
bridge=/home/vantai/inseclab/colab/dsh_bridge
export DSH_COLAB_BRIDGE_API_KEY="$(cat "$bridge/.colab_bridge.key")"
pgrep -f persistent_bridge >/dev/null || { echo "bridge down"; exit 3; }
echo "start $(date +%T)"
cd "$repo/output_TEST"
run() { local name=$1; shift; /usr/bin/python3 -B run_dsh.py --patch "$bridge/patch.colab.yml" --case-timeout 600 --out "$run_dir/$name" "$@" > "$run_dir/$name.log" 2>&1; echo "$name exit=$? $(date +%T)"; }
run M5_real  --skill M5 --cases M5/cases --cid M5-T01 --cid M5-T02 --cid M5-T03 --cid E2-001-NOINPUT
run M4_e2    --skill M4 --cases M4/cases --cid E2-001 --cid E2-018-NOSRC
run M5_synth --skill M5 --cases M5/cases --cid M5-T04 --cid M5-T05
run M4_synth --skill M4 --cases M4/cases --cid M4-T01 --cid M4-T02 --cid M4-T03 --cid M4-T04 --cid M4-T05 --cid M4-T06 --cid M4-T07 --cid M4-T08
cat "$run_dir"/*/scores.jsonl | /usr/bin/python3 -c "import sys,json; [print(r['cid'], r['status'], r.get('result_source',''), (r.get('failure') or '')[:120]) for r in map(json.loads, sys.stdin)]"
