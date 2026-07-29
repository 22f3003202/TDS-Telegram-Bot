# Data Analyst Telegram Bot

A Telegram bot that answers data-analysis questions using an LLM agent with tool use.

## Architecture

```
User (Telegram)
     ↓ text message
python-telegram-bot (long polling)
     ↓
agent.run() — OpenAI tool-calling loop
     ├─ execute_python  → subprocess (pandas, numpy, requests, bs4, openpyxl)
     └─ fetch_url       → httpx (auto-detects CSV/Excel/JSON/HTML)
     ↓
JSON reply + JSONL log → R2 public URL
```

## Quick start

```bash
# 1. Install
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. Configure
cp .env.example .env
# Fill in TELEGRAM_BOT_TOKEN, OPENAI_API_KEY, R2_*, LOG_URL

# 3. Run
python -m bot.main
```

## Environment variables

| Var | Required | Notes |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | yes | From @BotFather |
| `OPENAI_API_KEY` | yes | OpenAI key |
| `OPENAI_MODEL` | no | Default `gpt-4o` |
| `LOG_URL` | yes | Public URL to `run.jsonl` (the R2 URL) |
| `R2_ACCOUNT_ID` | yes | Cloudflare R2 account ID |
| `R2_ACCESS_KEY` | yes | R2 API token access key |
| `R2_SECRET_KEY` | yes | R2 API token secret key |
| `R2_BUCKET` | yes | R2 bucket name |
| `R2_PUBLIC_BASE_URL` | yes | e.g. `https://pub-xxx.r2.dev` |

## Deploying to Render

1. Push this repo to GitHub (public)
2. New → Blueprint → point at your repo
3. Render reads `render.yaml`, sets up the service
4. Fill in env vars in the Render dashboard
5. Test the bot on Telegram — message it `/start`, then a question

## R2 setup (10 min)

1. Cloudflare dashboard → R2 → Create bucket (e.g. `tds-bot-logs`)
2. R2 → Manage R2 API Tokens → Create API token with object read/write on that bucket
3. Bucket → Settings → Public Access → Connect a custom domain OR use the R2.dev subdomain
4. Your `R2_PUBLIC_BASE_URL` looks like `https://pub-xxxxxxxxxxxx.r2.dev`
5. Your `LOG_URL` is `{R2_PUBLIC_BASE_URL}/run.jsonl`

## How JSONL logging works

Every bot reply writes ONE JSON object to `run.jsonl`, including:
- timestamp, chat_id, user_message
- the full agent trace (every tool call + result)
- the final reply sent back to the user
- duration_ms, model

The file lives at `LOG_URL` and is updated in place. The grader `wget`s it for audit.

## File map

```
bot/
├── main.py              # Telegram handler + glue
├── agent.py             # LLM agent loop (OpenAI tool-calling)
├── config.py            # env vars
├── state.py             # in-memory chat history
├── logger.py            # JSONL writer + R2 mirror
└── tools/
    ├── python_runner.py # subprocess code execution
    └── fetcher.py       # URL fetch + auto-parse
```
