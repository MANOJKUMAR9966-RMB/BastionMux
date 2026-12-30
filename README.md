# BastionMux (BastionMux)

Hybrid local-and-cloud AI inference router with privacy airlock, sub-5ms TTL caching, and asynchronous DuckDB telemetry.

## Architecture
- **Privacy Airlock (`app/airlock.py`):** Regex + keyword inspection flags sensitive credentials/PII and locks requests locally on Ollama.
- **Sub-5ms TTL Cache (`app/cache.py`):** SHA-256 normalized `OrderedDict` cache with TTL expiration for instant repeat-query responses.
- **Complexity Router (`app/router.py`):** Scores prompt difficulty and routes simple/private requests to local Ollama (`qwen2.5:3b`) while escalating complex non-sensitive prompts to Cloud Gemini.
- **Async Telemetry (`app/telemetry.py`):** Background-threaded DuckDB logger tracking cache hits, route splits, airlock blocks, and latency.
- **Dashboard (`frontend/`):** React + Vite UI with live telemetry cards and routing badges.

## Quick Start (Windows)
1. Ensure Ollama is running (`ollama run qwen2.5:3b`).
2. Add `GEMINI_API_KEY` inside `backend/.env` (optional for local-only mode).
3. Double-click `start_BastionMux.bat` and open `http://localhost:5173`.

