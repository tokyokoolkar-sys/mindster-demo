# Mindster

A Calculus I study app (STACK 2026 demo). Ask questions answered only from your course PDFs, with every claim cited to a page. When an answer is wrong, Mindster checks the ideas it rests on, one at a time, until it finds the weak one.

- `backend/`: FastAPI + SQLite, Gemini for answers.
- `frontend/`: Next.js 16, React 19, Tailwind 4.
- `mockups/`: the HTML mockups the UI was built from.

## Run it

You need Python 3.12+ with [uv](https://docs.astral.sh/uv/), and Node 20+.

```powershell
cd backend; Copy-Item .env.example .env; uv sync; uv run python scripts/dev_server.py
```

Put your Gemini key in `backend/.env` first (`GEMINI_API_KEY=...`). The API then runs on http://127.0.0.1:8000.

In a second terminal:

```powershell
cd frontend; npm install; npm run dev -- --port 3300
```

Open http://localhost:3300 and click **Demo Account A**. The demo account comes with the Calculus I pack: a 20-page PDF, 25 concepts, chapters and practice problems. To see a trace, open **Test my understanding** and press **Play demo**.

Run the checks:

```powershell
cd backend; uv run pytest -q
```

```powershell
cd frontend; npx tsc --noEmit; npx eslint src
```

## Common problems

**`GEMINI_API_KEY is not set` when the backend starts or on the first question.**
Add the key to `backend/.env`. To run without one, set `REPLAY_ONLY=1` in `.env`: Mindster then only replays answers it cached from earlier calls with a key, and any new question fails.

**The page loads, but sign-in or every request fails.**
The backend isn't running, or isn't on port 8000. The frontend sends every `/api/...` call to `http://127.0.0.1:8000`. Start the backend first, or set `BACKEND_URL` before `npm run dev` if it runs somewhere else.

**No "Demo Account" buttons, or a demo login returns 404.**
The demo accounts are on only when `DEMO_ACCOUNTS=1`. `scripts/dev_server.py` sets it for you; set it yourself if you start uvicorn another way.

**Signed in, but you're logged out on every reload.**
Over plain `http://localhost` the session cookie must not be marked secure. `dev_server.py` sets `COOKIE_SECURE=0`; set it yourself if you start uvicorn another way.

**A style change doesn't show up, even after reloading.**
The Next dev server sometimes keeps serving old CSS on Windows. Stop it, clear its cache, start it again, then press Ctrl+Shift+R:

```powershell
Remove-Item -Recurse -Force frontend/.next/dev, frontend/.next/cache
```

**The demo course is missing chapters, or the data looks wrong.**
Reset the local database: stop the backend, delete `backend/data/`, start it again, and sign in with a demo account. It is rebuilt and reseeded on the first demo login.

**Port 8000 or 3300 is already in use.**
Another copy is still running. Close it, or find it with `Get-NetTCPConnection -LocalPort 8000` and stop that process.

## Secrets

`backend/.env` holds your API key. It is git-ignored; never commit it. `backend/.env.example` lists every setting with no values.
