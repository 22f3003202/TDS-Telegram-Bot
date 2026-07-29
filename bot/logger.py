"""Append-only JSONL logger, mirrored to Cloudflare R2."""
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import boto3
from bot.config import config

LOCAL_PATH = Path(tempfile.gettempdir()) / "run.jsonl"


class JSONLLogger:
    def __init__(self) -> None:
        self._entries: list[dict] = []
        self._r2_client = self._make_r2_client()
        self._load_existing()

    def _make_r2_client(self):
        if not (config.r2_account_id and config.r2_access_key and config.r2_secret_key and config.r2_bucket):
            return None
        return boto3.client(
            "s3",
            endpoint_url=f"https://{config.r2_account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=config.r2_access_key,
            aws_secret_access_key=config.r2_secret_key,
            region_name="auto",
        )

    def _load_existing(self) -> None:
        """Recover prior session's log from R2 so it doesn't get clobbered."""
        if not self._r2_client or not config.r2_bucket:
            return
        try:
            obj = self._r2_client.get_object(Bucket=config.r2_bucket, Key="run.jsonl")
            for line in obj["Body"].read().decode("utf-8").splitlines():
                line = line.strip()
                if line:
                    self._entries.append(json.loads(line))
        except Exception:
            pass  # first run, or R2 not yet populated

    def log(self, event: dict[str, Any]) -> None:
        event = {"timestamp": datetime.now(timezone.utc).isoformat(), **event}
        self._entries.append(event)
        self._write_local()
        self._upload_r2()

    def _write_local(self) -> None:
        try:
            LOCAL_PATH.write_text(
                "\n".join(json.dumps(e, ensure_ascii=False) for e in self._entries) + "\n"
            )
        except Exception as e:
            print(f"[logger] local write failed: {e}")

    def _upload_r2(self) -> None:
        if not self._r2_client or not config.r2_bucket:
            return
        try:
            body = (
                "\n".join(json.dumps(e, ensure_ascii=False) for e in self._entries).encode("utf-8")
                + b"\n"
            )
            self._r2_client.put_object(
                Bucket=config.r2_bucket,
                Key="run.jsonl",
                Body=body,
                ContentType="application/x-ndjson",
            )
        except Exception as e:
            # Never let logging crash the bot.
            print(f"[logger] R2 upload failed: {e}")

    def all_entries(self) -> list[dict]:
        return list(self._entries)


logger = JSONLLogger()
