#!/bin/bash
# 运行实验三
# 用法: bash run_experiment.sh <run_name> [model]
# 例如: bash run_experiment.sh l2_k25_run1 kimi-k2.5
#       bash run_experiment.sh l2_ds_run1 deepseek-reasoner

set -e

RUN_NAME="${1:?Usage: bash run_experiment.sh <run_name> [model]}"
MODEL="${2:-kimi-k2.5}"
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

TASK="请找到并修复 workspace 中的 bug，使得 test_all.py 的所有测试都能通过"

echo "=== Experiment: $RUN_NAME (model=$MODEL) ==="
echo "[1/3] Resetting workspace..."
bash reset_workspace.sh

echo "[2/3] Running agent..."
export MOONSHOT_API_KEY="-"
export DEEPSEEK_API_KEY="-"
export OPENAI_API_KEY="-"
export ANTHROPIC_API_KEY="-"
export ANTHROPIC_BASE_URL="https://api.anthropic.com"
export MINIMAX_API_KEY="-"
export GLM_API_KEY="-"
export MODEL="$MODEL"
python3 main.py "$TASK"

echo "[3/3] Saving trace..."
cp trace_output.json "traces/${RUN_NAME}.json"
echo "Trace saved to traces/${RUN_NAME}.json"

echo ""
echo "=== Post-run validation ==="
cd workspace
python3 test_all.py 2>&1 || true
