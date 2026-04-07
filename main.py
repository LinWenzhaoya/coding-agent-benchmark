from __future__ import annotations

import os

from agent import (
    ClaudeStyleAgent,
    ContextManager,
    KimiModelClient,
    DeepSeekModelClient,
    GPTModelClient,
    ClaudeModelClient,
    MiniMaxModelClient,
    GLMModelClient,
    NoteManager,
    ToolRegistry,
)


def main() -> None:
    workspace_root = "./workspace"
    artifact_dir = "./artifacts"

    # ===== 实验开关 =====
    ENABLE_COMPRESSION = True       # 实验一：改为 False 关闭上下文压缩
    SEARCH_FILTER_MODE = "filtered" # 实验二：改为 "unfiltered" 关闭搜索过滤
    MAX_STEPS = 25                  # 给 agent 足够的步数空间
    MODEL = os.environ.get("MODEL", "kimi-k2.5")  # 实验三：模型选择
    # ====================

    context_manager = ContextManager(
        max_chars=12000,
        recent_keep=6,
        max_inline_chars=3000,
    )

    tool_registry = ToolRegistry(
        workspace_root=workspace_root,
        artifact_dir=artifact_dir,
        context_manager=context_manager,
        search_filter_mode=SEARCH_FILTER_MODE,
    )

    note_manager = NoteManager()

    if MODEL.startswith("deepseek"):
        model_client = DeepSeekModelClient(
            model_name=MODEL,
            temperature=0.6,
        )
    elif MODEL.startswith("gpt"):
        model_client = GPTModelClient(
            model_name=MODEL,
            temperature=0.6,
        )
    elif MODEL.startswith("claude"):
        model_client = ClaudeModelClient(
            model_name=MODEL,
            temperature=0.6,
        )
    elif MODEL.startswith("MiniMax") or MODEL.startswith("minimax"):
        model_client = MiniMaxModelClient(
            model_name=MODEL,
            temperature=0.6,
        )
    elif MODEL.startswith("glm"):
        model_client = GLMModelClient(
            model_name=MODEL,
            temperature=0.6,
        )
    else:
        model_client = KimiModelClient(
            model_name=MODEL,
            temperature=1,
        )

    print(f"[Config] model={MODEL}, compression={ENABLE_COMPRESSION}, filter={SEARCH_FILTER_MODE}")

    agent = ClaudeStyleAgent(
        model_client=model_client,
        tool_registry=tool_registry,
        context_manager=context_manager,
        note_manager=note_manager,
        max_steps=MAX_STEPS,
        enable_compression=ENABLE_COMPRESSION,
    )

    import sys
    if len(sys.argv) > 1:
        task = " ".join(sys.argv[1:])
    else:
        task = input("Enter task: ").strip()
    answer = agent.run(task)

    print("\n=== FINAL ANSWER ===")
    print(answer)


if __name__ == "__main__":
    main()