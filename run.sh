#!/usr/bin/env bash
set -eu

cd "$(dirname "${BASH_SOURCE[0]}")"
backend=neo4j
case "${1:-}" in
    "") ;;
    --memory) backend=memory ;;
    *) echo "Usage: bash run.sh [--memory]" >&2; exit 2 ;;
esac

python=.venv/bin/python
if [[ ! -x "$python" || ! -f src/frontend/node_modules/vite/bin/vite.js ]]; then
    echo "Create .venv, install requirements-evidence.txt, and run npm ci in src/frontend." >&2
    exit 1
fi

export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
export EVIDENCE_GRAPH_ENABLED=1
export EVIDENCE_GRAPH_BACKEND="$backend"
export POLICY_GRAPH_BACKEND="$backend"
if [[ "$backend" == neo4j ]]; then
    export NEO4J_URI="${NEO4J_URI:-bolt://127.0.0.1:17687}"
    export NEO4J_USERNAME="${NEO4J_USERNAME:-neo4j}"
    export NEO4J_PASSWORD="${NEO4J_PASSWORD:-${EVIDENCE_NEO4J_PASSWORD:-evidence-local-only}}"
fi

"$python" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
api_pid=$!
(
    cd src/frontend
    exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173 --strictPort
) &
ui_pid=$!

stop_servers() {
    kill "$api_pid" "$ui_pid" 2>/dev/null || true
    wait "$api_pid" "$ui_pid" 2>/dev/null || true
}
trap stop_servers EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Open http://127.0.0.1:5173. Press Ctrl+C to stop both servers."
while kill -0 "$api_pid" "$ui_pid" 2>/dev/null; do
    sleep 1
done
echo "A server exited. Check the output above." >&2
exit 1
