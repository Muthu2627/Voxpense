# Voxpense

A voice-first household money notebook. Say "Lunch, 200 rupees, paid in cash" in Tamil, English or a mix; Voxpense reads it back, saves it only after you confirm, and answers questions like "How much did we spend this month?" out loud.

Built for the Wispr Flow "Voice-first India" hackathon. Theme: everyday access for all. State: Tamil Nadu.

## Run it

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bash
git clone https://github.com/Muthu2627/Voxpense.git
cd Voxpense
docker compose up --build
```

Open http://localhost:3000.

The app starts **without any keys**. Without a Gemini key, the voice assistant uses a simple built-in parser that handles short sentences such as "Lunch 200 cash".

### With a Gemini key (long and mixed-language sentences)

1. Copy `.env.example` to `.env`.
2. Paste your key from [Google AI Studio](https://aistudio.google.com/apikey) after `GEMINI_API_KEY=`.
3. Run `docker compose up --build` again.

`.env` is ignored by Git. Never commit a real key.

## Develop without Docker

Backend (Python 3.12):

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate        # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Frontend (Node 20), in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite forwards `/api` calls to the backend on port 8000.

## Project layout

```
backend/            FastAPI app (API under /api, also serves the built React app)
  app/main.py       routes
  app/config.py     settings from environment variables
frontend/           React (Vite) app
docs/
  voxpense-prototype.html      clickable UI prototype: the target for the real screens
  Voxpense_Planning_Notes.md   full plan: features, AI design, API contract, Round 2 scope
Dockerfile          builds the React app, then runs FastAPI on port 3000
docker-compose.yml  one command to start everything
.env.example        settings template (copy to .env)
```

## How it works

Speak (Wispr Flow or the in-app mic) → the text goes to `POST /api/ai` → Gemini turns it into structured data through function calling (Gemma when Gemini is over its limit, the simple parser when there is no key) → the server checks it, fills a reply template in the user's language, and the phone shows and speaks a confirm card → nothing is saved until the user says yes.

The AI only understands sentences. All totals are counted by code from the saved entries, so spoken numbers always match the data.

## Team

| Area | Owner |
| --- | --- |
| FastAPI, SQLite, APIs, seed data, Docker, hosting | Server |
| React screens, in-app mic, speech output, Tamil/English labels, TalkBack | Frontend |
| Gemini function calling, parser fallback, reply templates, tests, demo, deck | AI and product |

### Working together

1. Pull the latest `main`: `git pull`
2. Make a branch: `git switch -c your-feature`
3. Commit and push it: `git push -u origin your-feature`
4. Open a pull request on GitHub; someone else reviews and merges it.
