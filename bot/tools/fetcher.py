"""Fetch a public URL and return a text representation.

Auto-detects JSON / CSV / Excel / HTML and returns something the LLM can read.
"""
from __future__ import annotations

import io

import httpx
import pandas as pd
from bs4 import BeautifulSoup

from bot.config import config


def _truncate(s: str, n: int) -> str:
    if len(s) <= n:
        return s
    return s[:n] + f"\n...[truncated {len(s) - n} chars]"


async def fetch_url(url: str) -> str:
    """Fetch a URL and return a text representation suitable for an LLM."""
    try:
        async with httpx.AsyncClient(
            timeout=config.fetch_timeout_sec,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0 (data-analyst-bot/1.0)"},
        ) as client:
            resp = await client.get(url)
            resp.raise_for_status()
    except Exception as e:
        return f"[fetch error: {e!r}]"

    content_type = resp.headers.get("content-type", "").lower()
    body_bytes = resp.content
    body_text = body_bytes.decode("utf-8", errors="replace")
    url_lc = url.lower()

    try:
        # JSON
        if "json" in content_type:
            return _truncate(body_text, config.max_tool_output_chars)

        # Excel
        if "excel" in content_type or "spreadsheet" in content_type or url_lc.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(body_bytes))
            return _truncate(
                f"Excel: {len(df)} rows, columns: {list(df.columns)}\n\n"
                f"First 50 rows:\n{df.head(50).to_csv(index=False)}",
                config.max_tool_output_chars,
            )

        # CSV
        if "csv" in content_type or url_lc.endswith(".csv"):
            df = pd.read_csv(io.StringIO(body_text))
            return _truncate(
                f"CSV: {len(df)} rows, columns: {list(df.columns)}\n\n"
                f"First 50 rows:\n{df.head(50).to_csv(index=False)}",
                config.max_tool_output_chars,
            )

        # HTML / default
        soup = BeautifulSoup(body_text, "lxml")
        for tag in soup(["script", "style", "noscript", "iframe"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        # Collapse runs of blank lines
        lines = [ln for ln in text.splitlines() if ln.strip()]
        return _truncate("\n".join(lines), config.max_tool_output_chars)

    except Exception as e:
        return f"[parse error: {e!r}]\n\n--- raw (first 2KB) ---\n{body_text[:2000]}"
