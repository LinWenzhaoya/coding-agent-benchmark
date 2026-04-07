# Claude-style Coding Agent
from .agent import ClaudeStyleAgent
from .agent_types import Message, SessionState, TraceEntry, ToolCall, ToolResult, AgentDecision
from .context_manager import ContextManager
from .models import (
    BaseModelClient,
    KimiModelClient,
    GPTModelClient,
    ClaudeModelClient,
    DeepSeekModelClient,
    MiniMaxModelClient,
    GLMModelClient,
)
from .notes import NoteManager
from .prompts import build_agent_prompt, build_system_prompt
from .tools import ToolRegistry

__all__ = [
    "ClaudeStyleAgent",
    "Message",
    "SessionState",
    "TraceEntry",
    "ToolCall",
    "ToolResult",
    "AgentDecision",
    "ContextManager",
    "BaseModelClient",
    "KimiModelClient",
    "GPTModelClient",
    "ClaudeModelClient",
    "DeepSeekModelClient",
    "MiniMaxModelClient",
    "GLMModelClient",
    "NoteManager",
    "build_agent_prompt",
    "build_system_prompt",
    "ToolRegistry",
]
