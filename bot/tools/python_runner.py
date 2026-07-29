"""Run Python code in a subprocess with a timeout.

Pre-installed in the venv: pandas, numpy, requests, beautifulsoup4, openpyxl, lxml.
The code runs in a temp dir with stdout/stderr captured and returned as a string.
"""
from __future__ import annotations

import asyncio
import subprocess
import tempfile
import textwrap
from pathlib import Path

from bot.config import config


def _truncate(s: str, n: int) -> str:
    if len(s) <= n:
        return s
    return s[:n] + f"\n...[truncated {len(s) - n} chars]"


async def run_python(code: str) -> str:
    """Execute Python code and return a string of stdout+stderr."""
    def _exec() -> str:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            script = tmp_path / "script.py"
            # Dedent in case the LLM indents, but keep relative imports sane.
            script.write_text(textwrap.dedent(code))
            try:
                proc = subprocess.run(
                    ["python", str(script)],
                    capture_output=True,
                    text=True,
                    timeout=config.python_timeout_sec,
                    cwd=str(tmp_path),
                )
            except subprocess.TimeoutExpired:
                return f"[timeout after {config.python_timeout_sec}s]"
            except Exception as e:
                return f"[runner error: {e!r}]"

            out = proc.stdout or ""
            if proc.stderr:
                out += "\n[stderr]\n" + proc.stderr
            if proc.returncode != 0:
                out += f"\n[exit code: {proc.returncode}]"
            return out or "[no output]"

    try:
        result = await asyncio.to_thread(_exec)
    except Exception as e:
        return f"[runner fatal: {e!r}]"
    return _truncate(result, config.max_tool_output_chars)
