# Tally Personal Expense Tracker

A responsive Flask app for personal income, expenses, custom categories, category budgets, editable transaction history, and annual reports. MongoDB Atlas stores account and finance data. Groq AI and Edge TTS are optional integrations and are configured with environment variables.

## Requirements

- Python 3.10 or newer
- A MongoDB Atlas cluster and database user
- Optional: a Groq API key for the financial assistant
- Internet access for Edge TTS voice responses

## Run on Windows

Open this folder in VS Code, then run these commands in the integrated PowerShell terminal:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set a long random `SECRET_KEY` and your MongoDB Atlas `MONGO_URI`. In Atlas, allow the development machine's IP address in Network Access and grant the database user read/write access. Keep `.env` private; it is excluded from Git.

For Groq chat, add your key as `GROQ_API_KEY`. The selected model is `openai/gpt-oss-20b`. Voice output uses Edge TTS and the default Filipino English voice `en-PH-JamesNeural`; change `EDGE_TTS_VOICE` if needed. The dashboard and transaction features work without either AI integration.

Start the app:

```powershell
python app.py
```

Open `http://127.0.0.1:5000`. To enable Flask's development reloader while actively coding, set `FLASK_DEBUG=true` in `.env`. Do not enable debug mode on a public server.

## Tests

```powershell
python -m unittest discover -s tests
```

The included tests cover public authentication screens, invalid registration, and protected page redirects without needing a live database. Full transaction flows require a reachable MongoDB Atlas database.

## Data and deployment

The app creates unique email and budget indexes automatically. User passwords are stored as Werkzeug hashes, and finance records are queried by the authenticated user's ID. AI prompts use monthly aggregate totals and do not include transaction descriptions. Google Cloud deployment is not configured in this starter; before deploying, set production secrets, HTTPS, Atlas network rules, and a production WSGI server.
