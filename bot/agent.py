"""LLM agent loop with tool calling and strict JSON output."""
from __future__ import annotations

import json
import re
from typing import Any

from openai import AsyncOpenAI

from bot.config import config
from bot.state import ChatState
from bot.tools.python_runner import run_python
from bot.tools.fetcher import fetch_url


# ---------- Tool definitions (OpenAI function-calling format) ----------

TOOLS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "execute_python",
            "description": (
                "Run Python code in a subprocess. Available libraries: pandas, numpy, "
                "requests, beautifulsoup4, openpyxl, lxml. Returns stdout+stderr. "
                "Use for data analysis, calculations, and transformations."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Python code to execute. Use print() to produce output.",
                    }
                },
                "required": ["code"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_url",
            "description": (
                "Fetch a public URL. Auto-detects JSON/CSV/Excel/HTML and returns a text "
                "representation. Use to retrieve datasets from MOSPI, data.gov.in, etc."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Public URL to fetch.",
                    }
                },
                "required": ["url"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    },
]

SYSTEM_PROMPT = """You are a data analyst. Answer the user's data-analysis question by fetching public data and analyzing it.

You have two tools:
1. `fetch_url(url)` — fetches a public URL. Auto-detects CSV/Excel/JSON/HTML and returns a readable text representation. Use this to get data from MOSPI, data.gov.in, Wikipedia, and other public sources.
2. `execute_python(code)` — runs Python code with pandas, numpy, requests, beautifulsoup4, openpyxl, lxml available. Use this for data analysis, parsing, and calculation. Print results with print().

The user's last message contains the EXACT JSON shape you must respond with (it tells you the keys and structure). Follow it precisely.
IF there is no way to reach the answer using tools, you may return a reasonable answer in the correct JSON shape, based on your data, but do not make up data. If you cannot find the data, return an empty result in the correct shape.
Your final response must be a single JSON object matching that shape. No prose, no markdown, no code fences — just JSON."""


# ---------- Schema extraction ----------

_EXAMPLE_JSON_RE = re.compile(r"\{(?:[^{}]|\{[^{}]*\})*\}")


def extract_example_json(user_text: str) -> dict | None:
    """Pull the example JSON object out of the user's prompt.

    Looks for the first balanced {...} block and tries to parse it.
    """
    # Find every candidate {...}, prefer the one that parses as JSON.
    candidates = _EXAMPLE_JSON_RE.findall(user_text)
    for cand in reversed(candidates):  # the LAST one is usually the schema
        try:
            obj = json.loads(cand)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            continue
    return None


def _strip_log_url(schema: Any) -> Any:
    """We always inject log_url from main.py; remove it from the schema."""
    if isinstance(schema, dict):
        return {k: _strip_log_url(v) for k, v in schema.items() if k != "log_url"}
    if isinstance(schema, list):
        return [_strip_log_url(v) for v in schema]
    return schema


def example_to_json_schema(example: Any) -> dict:
    """Build a strict JSON schema from an example value."""
    if isinstance(example, dict):
        return {
            "type": "object",
            "properties": {k: example_to_json_schema(v) for k, v in example.items()},
            "required": list(example.keys()),
            "additionalProperties": False,
        }
    if isinstance(example, list):
        if example:
            return {"type": "array", "items": example_to_json_schema(example[0])}
        return {"type": "array", "items": {"type": "string"}}
    if isinstance(example, bool):
        return {"type": "boolean"}
    if isinstance(example, int):
        return {"type": "integer"}
    if isinstance(example, float):
        return {"type": "number"}
    if example is None:
        return {"type": "string"}
    return {"type": "string"}


# ---------- The agent loop ----------

class Agent:
    def __init__(self) -> None:
        self.client = AsyncOpenAI(api_key=config.openai_api_key)
        self.model = config.openai_model

    async def run(
        self,
        chat_state: ChatState,
        user_text: str,
    ) -> tuple[dict, list[dict]]:
        """Run the agent for one user message. Returns (final_answer, trace)."""
        trace: list[dict] = []

        # 1. Build the response_format from the example JSON in the prompt
        example = extract_example_json(user_text)
        response_format: dict | None = None
        if example:
            cleaned = _strip_log_url(example)
            response_format = {
                "type": "json_schema",
                "json_schema": {
                    "name": "answer",
                    "schema": example_to_json_schema(cleaned),
                    "strict": True,
                },
            }
            trace.append(
                {"type": "schema", "extracted": example, "sent_to_llm": cleaned}
            )

        # 2. Build messages: system + history + new user msg
        messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
        messages.extend(chat_state.to_openai_format(config.max_history_turns))
        # The most recent user message is already in history (added in main.py
        # before calling us), but make sure the last user turn is present.
        if not messages or messages[-1]["role"] != "user" or messages[-1]["content"] != user_text:
            messages.append({"role": "user", "content": user_text})

        # 3. Loop: call LLM, handle tool calls, repeat
        for iteration in range(config.max_agent_iterations):
            kwargs: dict = dict(
                model=self.model,
                messages=messages,
                tools=TOOLS,
            )
            if response_format is not None:
                kwargs["response_format"] = response_format

            resp = await self.client.chat.completions.create(**kwargs)
            msg = resp.choices[0].message

            # Some models stream tool calls; collect them
            if msg.tool_calls:
                # Persist the assistant turn verbatim (OpenAI requires the tool_calls field echoed)
                messages.append({
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                })

                for tc in msg.tool_calls:
                    name = tc.function.name
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}

                    if name == "execute_python":
                        result = await run_python(args.get("code", ""))
                    elif name == "fetch_url":
                        result = await fetch_url(args.get("url", ""))
                    else:
                        result = f"[unknown tool: {name}]"

                    # Don't push huge blobs back into the context
                    if len(result) > config.max_tool_output_chars:
                        result = result[: config.max_tool_output_chars] + "...[truncated]"

                    trace.append({
                        "type": "tool_call",
                        "iteration": iteration,
                        "tool": name,
                        "input": args,
                        "output_preview": result[:500],
                    })

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    })

                # Continue the loop
                continue

            # 4. No tool calls → final answer
            content = (msg.content or "").strip()
            try:
                final = json.loads(content)
            except json.JSONDecodeError:
                # Model didn't return valid JSON; nudge it once
                trace.append({
                    "type": "parse_error",
                    "iteration": iteration,
                    "raw": content[:500],
                })
                messages.append({
                    "role": "user",
                    "content": (
                        "Your last reply was not valid JSON. "
                        "Reply with ONLY the JSON object, nothing else."
                    ),
                })
                continue

            # Sanity: must be a dict with an "answer" key
            if not isinstance(final, dict) or "answer" not in final:
                trace.append({
                    "type": "shape_error",
                    "iteration": iteration,
                    "got": final,
                })
                return (
                    {"answer": "ERROR: agent returned wrong shape", "raw": final},
                    trace,
                )

            trace.append({"type": "final_answer", "iteration": iteration, "content": final})
            return final, trace

        # 5. Ran out of iterations
        return (
            {"answer": "ERROR: agent exceeded max iterations"},
            trace,
        )


# Module-level singleton
agent = Agent()
