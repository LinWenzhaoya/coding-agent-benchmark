from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from openai import OpenAI
import anthropic

from .agent_types import AgentDecision, Message, ToolCall


def _try_parse_tool_json(raw: str) -> AgentDecision | None:
    """Try to parse a TOOL JSON string, with fallback for malformed JSON."""
    raw = raw.strip()
    # Strip markdown code fences if present
    if raw.startswith("```"):
        raw = re.sub(r"^```\w*\n?", "", raw)
        raw = re.sub(r"\n?```$", "", raw)
        raw = raw.strip()

    # First try direct parse
    try:
        data = json.loads(raw)
        return AgentDecision(
            kind="tool",
            tool_call=ToolCall(
                tool_name=data["tool_name"],
                arguments=data.get("arguments", {}),
            ),
        )
    except json.JSONDecodeError:
        pass

    # Fallback: extract tool_name and arguments via regex
    name_match = re.search(r'"tool_name"\s*:\s*"([^"]+)"', raw)
    if not name_match:
        return None

    tool_name = name_match.group(1)
    args = {}

    # Try to extract the arguments object
    args_match = re.search(r'"arguments"\s*:\s*\{(.+)\}\s*\}', raw, re.DOTALL)
    if args_match:
        args_body = args_match.group(1)
        # Parse individual key-value pairs (handles simple string values)
        for kv in re.finditer(r'"(\w+)"\s*:\s*"((?:[^"\\]|\\.)*)"|"(\w+)"\s*:\s*([^,}\s]+)', args_body):
            if kv.group(1):
                args[kv.group(1)] = kv.group(2)
            elif kv.group(3):
                val = kv.group(4)
                # Try to parse as int/float/bool/null
                if val == "null":
                    args[kv.group(3)] = None
                elif val in ("true", "false"):
                    args[kv.group(3)] = val == "true"
                else:
                    try:
                        args[kv.group(3)] = int(val)
                    except ValueError:
                        try:
                            args[kv.group(3)] = float(val)
                        except ValueError:
                            args[kv.group(3)] = val

    return AgentDecision(
        kind="tool",
        tool_call=ToolCall(tool_name=tool_name, arguments=args),
    )


def parse_agent_response(text: str) -> AgentDecision:
    text = text.strip()

    # Helper: try to parse TOOL JSON from a raw string
    def _try_tool(raw: str) -> AgentDecision | None:
        return _try_parse_tool_json(raw)

    if text.startswith("TOOL:"):
        result = _try_tool(text[len("TOOL:"):])
        if result:
            return result

    if text.startswith("FINAL:"):
        return AgentDecision(
            kind="final",
            final_answer=text[len("FINAL:"):].strip(),
        )

    # Fallback: model may have prepended explanation before TOOL:/FINAL:
    tool_idx = text.find("\nTOOL:")
    if tool_idx != -1:
        result = _try_tool(text[tool_idx + len("\nTOOL:"):])
        if result:
            return result

    final_idx = text.find("\nFINAL:")
    if final_idx != -1:
        return AgentDecision(
            kind="final",
            final_answer=text[final_idx + len("\nFINAL:"):].strip(),
        )

    return AgentDecision(
        kind="final",
        final_answer=f"Model produced invalid format:\n{text}",
    )


def _is_invalid_format(decision: AgentDecision) -> bool:
    """Check if a decision represents a format parse failure."""
    return (
        decision.kind == "final"
        and decision.final_answer is not None
        and decision.final_answer.startswith("Model produced invalid format:")
    )


_FORMAT_RETRY_FEEDBACK = (
    "\n\n[SYSTEM FEEDBACK] Your previous output could not be parsed as a valid action. "
    "Please respond strictly in ONE of these two formats:\n\n"
    "Format A — call a tool:\n"
    "TOOL:\n"
    '{"tool_name": "tool_name_here", "arguments": {"arg1": "value1"}}\n\n'
    "Format B — give your final answer:\n"
    "FINAL:\n"
    "Your final answer text here\n\n"
    "Do NOT include any other text before TOOL: or FINAL:. Start your response with one of those two prefixes."
)


class BaseModelClient:
    """Base class with shared decide_next_action (format-retry) and summarize_history."""

    def _call_model(self, prompt: str) -> Tuple[str, Dict[str, int]]:
        """Subclasses must implement. Returns (text, {"input_tokens": ..., "output_tokens": ...})."""
        raise NotImplementedError

    def decide_next_action(self, prompt: str) -> Tuple[str, AgentDecision, Dict]:
        """Call model, parse response, retry up to 2 times on format failure.

        Returns (raw_text, decision, usage_dict).
        usage_dict contains input_tokens, output_tokens (cumulative across retries)
        and format_retries count.
        """
        total_usage: Dict[str, int] = {"input_tokens": 0, "output_tokens": 0, "format_retries": 0}

        raw, usage = self._call_model(prompt)
        total_usage["input_tokens"] += usage.get("input_tokens", 0)
        total_usage["output_tokens"] += usage.get("output_tokens", 0)

        decision = parse_agent_response(raw)

        # Retry loop on format failure (max 2 retries)
        retry_prompt = prompt
        for _ in range(2):
            if not _is_invalid_format(decision):
                break

            total_usage["format_retries"] += 1
            print(f"  [Format retry {total_usage['format_retries']}/2: model output could not be parsed, retrying...]")

            retry_prompt = prompt + _FORMAT_RETRY_FEEDBACK
            raw, usage = self._call_model(retry_prompt)
            total_usage["input_tokens"] += usage.get("input_tokens", 0)
            total_usage["output_tokens"] += usage.get("output_tokens", 0)
            decision = parse_agent_response(raw)

        return raw, decision, total_usage

    def summarize_history(self, messages: List[Message]) -> str:
        history_text = []
        for msg in messages:
            label = msg.role.upper()
            if msg.name:
                label += f" ({msg.name})"
            history_text.append(f"[{label}]\n{msg.content}")

        prompt = (
            "Summarize the earlier coding-agent conversation.\n"
            "Focus on:\n"
            "1. current task goal\n"
            "2. key files inspected\n"
            "3. key facts discovered\n"
            "4. failed hypotheses or dead ends\n"
            "5. current likely next step\n\n"
            "Conversation:\n"
            + "\n\n".join(history_text)
        )
        text, _ = self._call_model(prompt)
        return text


class KimiModelClient(BaseModelClient):
    def __init__(
        self,
        model_name: str = "kimi-k2.5",
        api_key: Optional[str] = None,
        temperature: float = 0.6,
    ) -> None:
        self.model_name = model_name
        self.temperature = temperature
        self.client = OpenAI(
            api_key=api_key or os.environ.get("MOONSHOT_API_KEY"),
            base_url="https://api.moonshot.cn/v1",
        )

    def _call_model(self, prompt: str) -> Tuple[str, Dict[str, int]]:
        for attempt in range(5):
            try:
                completion = self.client.chat.completions.create(
                    model=self.model_name,
                    temperature=self.temperature,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                )
                usage = {
                    "input_tokens": getattr(completion.usage, "prompt_tokens", 0) or 0,
                    "output_tokens": getattr(completion.usage, "completion_tokens", 0) or 0,
                }
                return completion.choices[0].message.content.strip(), usage
            except Exception as e:
                err_str = str(e)
                retryable = "429" in err_str or "504" in err_str or "502" in err_str or "timeout" in err_str.lower()
                if retryable and attempt < 4:
                    wait = (attempt + 1) * 10
                    print(f"  [API error: {err_str[:80]}... retrying in {wait}s (attempt {attempt+1}/5)]")
                    time.sleep(wait)
                    continue
                raise


class GPTModelClient(BaseModelClient):
    def __init__(
        self,
        model_name: str = "gpt-4.1",
        api_key: Optional[str] = None,
        temperature: float = 0.6,
    ) -> None:
        self.model_name = model_name
        self.temperature = temperature
        self.client = OpenAI(
            api_key=api_key or os.environ.get("OPENAI_API_KEY"),
        )

    def _call_model(self, prompt: str) -> Tuple[str, Dict[str, int]]:
        for attempt in range(5):
            try:
                completion = self.client.chat.completions.create(
                    model=self.model_name,
                    temperature=self.temperature,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                )
                usage = {
                    "input_tokens": getattr(completion.usage, "prompt_tokens", 0) or 0,
                    "output_tokens": getattr(completion.usage, "completion_tokens", 0) or 0,
                }
                return completion.choices[0].message.content.strip(), usage
            except Exception as e:
                err_str = str(e)
                retryable = "429" in err_str or "504" in err_str or "502" in err_str or "timeout" in err_str.lower()
                if retryable and attempt < 4:
                    wait = (attempt + 1) * 10
                    print(f"  [API error: {err_str[:80]}... retrying in {wait}s (attempt {attempt+1}/5)]")
                    time.sleep(wait)
                    continue
                raise


class ClaudeModelClient(BaseModelClient):
    def __init__(
        self,
        model_name: str = "claude-opus-4-6",
        api_key: Optional[str] = None,
        temperature: float = 0.6,
    ) -> None:
        self.model_name = model_name
        self.temperature = temperature
        self.client = anthropic.Anthropic(
            api_key=api_key or os.environ.get("ANTHROPIC_API_KEY"),
        )

    def _call_model(self, prompt: str) -> Tuple[str, Dict[str, int]]:
        for attempt in range(5):
            try:
                message = self.client.messages.create(
                    model=self.model_name,
                    max_tokens=4096,
                    temperature=self.temperature,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                )
                usage = {
                    "input_tokens": getattr(message.usage, "input_tokens", 0) or 0,
                    "output_tokens": getattr(message.usage, "output_tokens", 0) or 0,
                }
                return message.content[0].text.strip(), usage
            except Exception as e:
                err_str = str(e)
                retryable = "429" in err_str or "504" in err_str or "502" in err_str or "529" in err_str or "timeout" in err_str.lower()
                if retryable and attempt < 4:
                    wait = (attempt + 1) * 10
                    print(f"  [API error: {err_str[:80]}... retrying in {wait}s (attempt {attempt+1}/5)]")
                    time.sleep(wait)
                    continue
                raise


class DeepSeekModelClient(BaseModelClient):
    def __init__(
        self,
        model_name: str = "deepseek-reasoner",
        api_key: Optional[str] = None,
        temperature: float = 0.6,
    ) -> None:
        self.model_name = model_name
        self.temperature = temperature
        self.client = OpenAI(
            api_key=api_key or os.environ.get("DEEPSEEK_API_KEY"),
            base_url="https://api.deepseek.com",
        )

    def _call_model(self, prompt: str) -> Tuple[str, Dict[str, int]]:
        for attempt in range(5):
            try:
                kwargs: Dict[str, Any] = {
                    "model": self.model_name,
                    "messages": [{"role": "user", "content": prompt}],
                }
                # deepseek-reasoner does not support temperature; chat models do
                if "reasoner" not in self.model_name:
                    kwargs["temperature"] = self.temperature
                completion = self.client.chat.completions.create(**kwargs)
                usage = {
                    "input_tokens": getattr(completion.usage, "prompt_tokens", 0) or 0,
                    "output_tokens": getattr(completion.usage, "completion_tokens", 0) or 0,
                }
                return completion.choices[0].message.content.strip(), usage
            except Exception as e:
                err_str = str(e)
                retryable = "429" in err_str or "504" in err_str or "502" in err_str or "timeout" in err_str.lower()
                if retryable and attempt < 4:
                    wait = (attempt + 1) * 10
                    print(f"  [API error: {err_str[:80]}... retrying in {wait}s (attempt {attempt+1}/5)]")
                    time.sleep(wait)
                    continue
                raise


def _strip_think_tags(text: str) -> str:
    """Remove <think>...</think> blocks from reasoning model output."""
    return re.sub(r"<think>[\s\S]*?</think>\s*", "", text).strip()


class MiniMaxModelClient(BaseModelClient):
    def __init__(
        self,
        model_name: str = "MiniMax-M2.7",
        api_key: Optional[str] = None,
        temperature: float = 0.6,
    ) -> None:
        self.model_name = model_name
        self.temperature = temperature
        self.client = OpenAI(
            api_key=api_key or os.environ.get("MINIMAX_API_KEY"),
            base_url="https://api.minimax.chat/v1",
        )

    def _call_model(self, prompt: str) -> Tuple[str, Dict[str, int]]:
        for attempt in range(5):
            try:
                completion = self.client.chat.completions.create(
                    model=self.model_name,
                    temperature=self.temperature,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                )
                raw_text = (completion.choices[0].message.content or "").strip()
                text = _strip_think_tags(raw_text)
                usage = {
                    "input_tokens": getattr(completion.usage, "prompt_tokens", 0) or 0,
                    "output_tokens": getattr(completion.usage, "completion_tokens", 0) or 0,
                }
                return text, usage
            except Exception as e:
                err_str = str(e)
                retryable = "429" in err_str or "504" in err_str or "502" in err_str or "529" in err_str or "timeout" in err_str.lower()
                if retryable and attempt < 4:
                    wait = (attempt + 1) * 10
                    print(f"  [API error: {err_str[:80]}... retrying in {wait}s (attempt {attempt+1}/5)]")
                    time.sleep(wait)
                    continue
                raise


class GLMModelClient(BaseModelClient):
    def __init__(
        self,
        model_name: str = "glm-5-turbo",
        api_key: Optional[str] = None,
        temperature: float = 0.6,
    ) -> None:
        self.model_name = model_name
        self.temperature = temperature
        self.client = OpenAI(
            api_key=api_key or os.environ.get("GLM_API_KEY"),
            base_url="https://open.bigmodel.cn/api/paas/v4",
        )

    def _call_model(self, prompt: str) -> Tuple[str, Dict[str, int]]:
        for attempt in range(5):
            try:
                time.sleep(3)  # Rate-limit guard for GLM reasoning model
                completion = self.client.chat.completions.create(
                    model=self.model_name,
                    temperature=self.temperature,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                )
                text = (completion.choices[0].message.content or "").strip()
                usage = {
                    "input_tokens": getattr(completion.usage, "prompt_tokens", 0) or 0,
                    "output_tokens": getattr(completion.usage, "completion_tokens", 0) or 0,
                }
                return text, usage
            except Exception as e:
                err_str = str(e)
                retryable = "429" in err_str or "504" in err_str or "502" in err_str or "529" in err_str or "timeout" in err_str.lower()
                if retryable and attempt < 4:
                    wait = (attempt + 1) * 15
                    print(f"  [API error: {err_str[:80]}... retrying in {wait}s (attempt {attempt+1}/5)]")
                    time.sleep(wait)
                    continue
                raise
