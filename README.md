# CommuteSmart

CommuteSmart compares the weekly cost and travel time of commuting in New York City by subway, bus, Citi Bike or car. You can save a plan, track spending against a weekly budget and export a text summary.

This was a solo hackathon project from April 2026. It is a demo, not a trip planner to rely on.

![Planner comparing Citi Bike, subway and driving](docs/screenshots/planner-desktop.png)

## What it does

- **Applies the weekly fare cap for you.** Subway and local bus cost stops at the 7-day cap. It is not a separate plan to pick.
- **Shows where prices come from.** The planner lists every price, its source and the date it was checked. Prices without an official source are labeled estimates.
- **Works without API keys.** Demo mode knows NYC neighborhoods, ZIP codes and CUNY campuses. It asks for a clearer address when it does not recognize one.
- **Tracks spending.** Add expenses on the dashboard and see weekly and monthly totals in Finance.

## Run locally

Use Python 3.12. Create a virtual environment with `python -m venv .venv`. Activate it with `source .venv/bin/activate` on macOS or Linux, or `.venv\Scripts\Activate.ps1` in Windows PowerShell.

Copy `.env.example` to `.env` for a demo without API keys. Then run the following commands from the project directory.

```sh
python -m pip install -r requirements.txt
python app.py
```

Open [localhost](http://127.0.0.1:5000/), continue as a guest and try a route from Astoria, Queens to Baruch College. Add an expense on the dashboard, then open Finance to check the total and export your summary.

## Screenshots

The account and spending in these screenshots are made up.

| Page | Desktop | Phone |
| --- | --- | --- |
| Planner | [View](docs/screenshots/planner-desktop.png) | [View](docs/screenshots/planner-phone.png) |
| Prices and sources | [View](docs/screenshots/prices-desktop.png) | [View](docs/screenshots/prices-phone.png) |
| Address not recognized | [View](docs/screenshots/unknown-address-desktop.png) | [View](docs/screenshots/unknown-address-phone.png) |
| Dashboard | [View](docs/screenshots/dashboard-desktop.png) | [View](docs/screenshots/dashboard-phone.png) |
| Finance | [View](docs/screenshots/finance-desktop.png) | [View](docs/screenshots/finance-phone.png) |

## Update prices

All prices are in `PRICES` in `config.py`, each with a source link and a checked date. Change the amount, source and date together, then update `PRICES_CHECKED`. Set `verified=False` when the operator's own page does not confirm a price. Known future changes are in `UPCOMING_PRICE_CHANGES`, which the app shows but does not apply.

## How distances are estimated

Without a Google Maps key, the app matches each address to a neighborhood, ZIP code or campus in `services/places.py`. It multiplies the straight-line distance by 1.3 to allow for streets and tracks, with a 0.5 mile minimum. Drives to or from Staten Island go through the Verrazzano-Narrows Bridge.

Travel time uses average speeds of 14 mph for transit, 18 mph for driving and 9 mph for cycling, plus 10 minutes of walking and waiting for transit and 5 minutes for parking. These are assumptions, not measurements.

## Limits

- Distances and times can be well off for a real trip. Neighborhood centers are approximate, and an address with only a borough uses the middle of that borough.
- Demo mode covers the five boroughs only.
- Citi Bike costs use classic bikes. The app does not check whether there is a station near you. Riders commuting four or more days a week are priced on the annual membership.
- Driving costs assume E-ZPass at peak hours. The app adds the congestion toll, the Verrazzano-Narrows Bridge and a Port Authority crossing from New Jersey when the trip suggests them. It does not add other tolled bridges and tunnels or crossing credits.
- Parking costs are rough guesses with no published source.
- Express buses, commuter rail, PATH, ferries and reduced fares are not included.
- "You saved" in Finance compares your spending with a fixed $48 a week, which is a leftover hackathon assumption.

## Data and configuration

- **Guest mode** stores a temporary plan and spending entries in the browser session. Sign out to clear them. Accounts use a local SQLite database, `commutesmart.db`.
- **Demo mode** uses `COMMUTESMART_OFFLINE=1` to skip external service calls on the server. Browser fonts, icons and charts use CDNs. When charts are unavailable, Finance lists the totals.
- **Connected mode** uses `COMMUTESMART_OFFLINE=0`. Optional provider keys are listed in `.env.example`. Keep real keys private.
- **Hosting** requires HTTPS and a stable, random `FLASK_SECRET_KEY` in production. The local default changes on restart. Use persistent storage for SQLite if accounts must survive redeployment.

## Tests

```sh
python -m unittest discover -s tests -p "*.py"
```

The suite covers prices, the fare cap, address matching, distance estimates, sessions, budgets, spending history, chat with a simulated provider and transit service responses. Check `/health` for server availability.

## Credits

Built solo by Christopher Torres in April 2026.
