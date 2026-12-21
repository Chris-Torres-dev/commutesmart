# CommuteSmart

Compare the time and weekly cost of getting to class in New York City by subway, bus, bike, car or on foot. Save a plan, track spending against a weekly budget and export a text summary.

## Run locally

Use Python 3.12. Create a virtual environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on macOS or Linux, or `.venv\Scripts\Activate.ps1` in Windows PowerShell.

Copy `.env.example` to `.env` for a demo without API keys. Then run the following commands from the project directory.

```sh
python -m pip install -r requirements.txt
python app.py
```

Open [localhost](http://127.0.0.1:5000/), continue as a guest and try a route from Brooklyn to Manhattan. Add an expense on the dashboard, then open Finance to check the total and export your summary.

## Data and configuration

- **Guest mode** stores a temporary plan and spending entries in the browser session. Sign out to clear them. Accounts use a local SQLite database, `commutesmart.db`.
- **Demo mode** uses `COMMUTESMART_OFFLINE=1` to skip external service calls on the server. Browser fonts, icons and charts use CDNs. When charts are unavailable, Finance lists the totals.
- **Estimates** use sample fares and borough-level distances. Check current prices and schedules before traveling.
- **Connected mode** uses `COMMUTESMART_OFFLINE=0`. Optional provider keys are listed in `.env.example`. Keep real keys private.
- **Hosting** requires HTTPS and a stable, random `FLASK_SECRET_KEY` in production. The local default changes on restart. Use persistent storage for SQLite if accounts must survive redeployment.

## Tests

```sh
python -m unittest discover -s tests -p "*.py"
```

The suite exercises session handling, budgets, spending history, chat with a simulated provider, and transit service responses. Check `/health` for server availability.
