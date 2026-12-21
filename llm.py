"""
LLM provider — xAI Grok via the OpenAI-compatible API.

Required env var:  GROK_API_KEY
Optional env vars:
  GROK_FAST_MODEL   (default: grok-3)  used for extraction tasks
  GROK_SMART_MODEL  (default: grok-3)  used for reasoning tasks
"""
from __future__ import annotations

import json
import os

from openai import OpenAI

_BASE_URL   = "https://api.x.ai/v1"
FAST_MODEL  = os.getenv("GROK_FAST_MODEL",  "grok-3")
SMART_MODEL = os.getenv("GROK_SMART_MODEL", "grok-3")


def _client() -> OpenAI:
    api_key = os.getenv("GROK_API_KEY") or os.getenv("XAI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROK_API_KEY is not set. "
            "Get your key at https://console.x.ai and run:\n"
            "  export GROK_API_KEY=xai-..."
        )
    return OpenAI(api_key=api_key, base_url=_BASE_URL)


def _to_openai_tool(tool: dict) -> dict:
    return {
        "type": "function",
        "function": {
            "name":        tool["name"],
            "description": tool["description"],
            "parameters":  tool["input_schema"],
        },
    }


def chat(
    messages: list,
    system: str = "",
    model: str = SMART_MODEL,
    max_tokens: int = 600,
) -> str:
    all_messages = []
    if system:
        all_messages.append({"role": "system", "content": system})
    all_messages.extend(messages)

    resp = _client().chat.completions.create(
        model=model,
        messages=all_messages,
        max_tokens=max_tokens,
    )
    return resp.choices[0].message.content or ""


def extract_with_tool(prompt: str, tool: dict, model: str = FAST_MODEL) -> dict:
    """Single-shot extraction using function calling.

    Falls back to asking for raw JSON in the response text if the model
    returns no tool_calls (some Grok variants ignore tool_choice).
    """
    client = _client()
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        tools=[_to_openai_tool(tool)],
        tool_choice={"type": "function", "function": {"name": tool["name"]}},
        max_tokens=1024,
    )

    msg = resp.choices[0].message
    if msg.tool_calls:
        return json.loads(msg.tool_calls[0].function.arguments)

    # Fallback: ask again without tool_choice, request raw JSON
    fallback = client.chat.completions.create(
        model=model,
        max_tokens=1024,
        messages=[
            {
                "role": "user",
                "content": (
                    prompt
                    + "\n\nReturn ONLY a valid JSON object matching this schema "
                    f"(no markdown, no prose):\n{json.dumps(tool['input_schema'], indent=2)}"
                ),
            }
        ],
    )
    text = (fallback.choices[0].message.content or "").strip()
    # Strip markdown code fences if present
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return json.loads(text.strip())


def chat_with_tool(
    messages: list,
    system: str,
    tool: dict,
    model: str = SMART_MODEL,
    max_tokens: int = 400,
) -> dict:
    """Multi-turn chat ending with a forced tool call for structured output."""
    all_messages = []
    if system:
        all_messages.append({"role": "system", "content": system})
    all_messages.extend(messages)

    resp = _client().chat.completions.create(
        model=model,
        messages=all_messages,
        tools=[_to_openai_tool(tool)],
        tool_choice={"type": "function", "function": {"name": tool["name"]}},
        max_tokens=max_tokens,
    )

    msg = resp.choices[0].message
    if msg.tool_calls:
        return json.loads(msg.tool_calls[0].function.arguments)

    # Fallback: parse JSON from text response
    text = (msg.content or "").strip()
    if text.startswith("```"):
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    return json.loads(text.strip())
