# Swansea Harriers Senior Men Rankings Database

A web application that scrapes Power of 10 data for Swansea Harriers Senior Men and provides clean, queryable rankings for track and road events.

## Features

- ✅ **Automated Scraping**: Power of 10 data collection with retries and rate limiting
- ✅ **Smart Rankings**: Personal Bests (PB), Season Bests (12-month rolling window), and Recent form
- ✅ **Active Athletes**: Automatic filtering of athletes with results in the last 5 years
- ✅ **Multiple Events**: 800m, 1500m, 3000m, 5000m (track/road), 10000m (track/road), Half Marathon, Marathon
- ✅ **RESTful API**: JSON endpoints with CSV export capability
- ✅ **Secure Access**: Token-based authentication for all endpoints
- ✅ **Production Ready**: Postgres support, Docker deployment, health checks

## Quick Start (Local Development)

### Prerequisites

- Python 3.11+
- pip or pip3

### Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/cleverly87/SwanseaHarrierPO10.git
   cd SwanseaHarrierPO10/swansea_harriers_project
   ```

2. **Create virtual environment** (recommended)
   ```bash
   python -m venv venv
   
   # Windows
   venv\Scripts\activate
   
   # Mac/Linux
   source venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   make install
   # or
   pip install -r requirements.txt
   ```

4. **Configure environment**
   ```bash
   # Copy the example environment file
   cp .env.example .env
   
   # Edit .env and set your tokens (optional for local dev)
   # For local development, you can leave ACCESS_TOKEN empty to disable auth
   ```

5. **Initialize database**
   ```bash
   make init-db
   ```

6. **Run initial scrape** (optional, takes 5-10 minutes)
   ```bash
   make scrape
   ```

7. **Start development server**
   ```bash
   make dev
   ```

8. **Open browser**
   ```
   http://localhost:5000
   ```

## Data Dictionary

### Personal Best (PB)
The **all-time best** performance for an athlete in a specific event, regardless of when it occurred.

### Season Best (SB)
The **best performance in the last 12 months** (rolling window). This is NOT a calendar year season - it's always the last 12 months from today.

### Recent Best
The **best performance in a configurable window** (default: 12 months). This is used for current-form rankings.

### Active Athletes
An athlete is marked "active" if they have **at least one result in the last 5 years**.

### Canonical Events
Events are normalized to canonical names:
- `800`, `1500`, `3000`
- `5000_track`, `5k_road` (split road vs track)
- `10000_track`, `10k_road` (split road vs track)
- `half_marathon`, `marathon`
- `parkrun` (optional)

## API Endpoints

All endpoints require an `ACCESS_TOKEN` (except `/healthz`). Pass it via:
- Query param: `?key=YOUR_TOKEN`
- Header: `Authorization: Bearer YOUR_TOKEN`
- Cookie: `access_token=YOUR_TOKEN`

### Public Endpoints

#### `GET /healthz`
Health check endpoint (no auth required).

**Response:**
```json
{
  "ok": true,
  "status": "healthy"
}
```

#### `GET /api/rankings`
Get rankings for a specific event.

**Query Parameters:**
- `event`: Event name (default: `5k_road`)
- `only_active`: `true`|`false` (default: `true`)
- `age_groups`: Comma-separated list (default: `SEN,V35,V40,V45,V50,V55,V60`)
- `limit`: Optional integer to limit results

**Example:**
```bash
curl "https://your-app.onrender.com/api/rankings?event=5k_road&only_active=true&key=YOUR_TOKEN"
```

**Response:**
```json
{
  "event": "5k_road",
  "event_label": "5K (road)",
  "only_active": true,
  "age_groups": ["SEN", "V35", "V40"],
  "count": 42,
  "rankings": [
    {
      "athlete_id": "12345",
      "name": "John Doe",
      "age_group": "SEN",
      "club": "Swansea Harriers",
      "pb_value": "15:23",
      "pb_year": 2023,
      "sb_value": "15:45",
      "sb_date": "2024-09-15",
      "sb_venue": "Cardiff",
      "recent_best_value": "15:45",
      "recent_best_date": "2024-09-15",
      "recent_best_venue": "Cardiff"
    }
  ]
}
```

#### `GET /api/athlete/<athlete_id>`
Get detailed athlete profile with performances.

**Example:**
```bash
curl "https://your-app.onrender.com/api/athlete/12345?key=YOUR_TOKEN"
```

#### `GET /api/export/rankings`
Export rankings to CSV (same params as `/api/rankings`).

**Example:**
```bash
curl "https://your-app.onrender.com/api/export/rankings?event=5k_road&key=YOUR_TOKEN" -o rankings.csv
```

### Admin Endpoints

#### `POST /admin/refresh`
Trigger manual scraper refresh. Requires `ADMIN_TOKEN`.

**Example:**
```bash
curl -X POST "https://your-app.onrender.com/admin/refresh" \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN"
```

## Deployment to Render

### Option 1: One-Click Deploy with render.yaml

1. **Push code to GitHub** (if not already)
   ```bash
   git add .
   git commit -m "Ready for deployment"
   git push origin Initial-architechture
   ```

2. **Connect to Render**
   - Go to [render.com](https://render.com)
   - Click "New" → "Blueprint"
   - Connect your GitHub repository
   - Render will detect `render.yaml` and create all resources

3. **Set environment variables** (Render will auto-generate tokens)
   - `ACCESS_TOKEN`: Auto-generated (note it down!)
   - `ADMIN_TOKEN`: Auto-generated (note it down!)

4. **Wait for deployment** (5-10 minutes)
   - Web service will be available at: `https://swansea-harriers-rankings.onrender.com`
   - Database will be automatically provisioned
   - Cron job will run Mondays and Thursdays at 2 AM

### Option 2: Manual Setup

1. **Create PostgreSQL Database**
   - In Render dashboard: New → PostgreSQL
   - Name: `swansea-harriers-db`
   - Plan: Free
   - Note the connection string

2. **Create Web Service**
   - New → Web Service
   - Connect your repo
   - Runtime: Docker
   - Add environment variables:
     ```
     DATABASE_URL=<from your postgres instance>
     ACCESS_TOKEN=<generate a secure random string>
     ADMIN_TOKEN=<generate another secure random string>
     SCRAPE_CLUBS=Swansea Harriers
     RECENT_MONTHS=12
     ACTIVE_YEARS=5
     ```

3. **Create Cron Job** (for scraping)
   - New → Cron Job
   - Schedule: `0 2 * * 1,4` (Mondays and Thursdays at 2 AM)
   - Docker Command: `python -m app.scraper`
   - Use same environment variables as web service

### Initial Data Population

After deployment, trigger the first scrape:

```bash
curl -X POST "https://your-app.onrender.com/admin/refresh" \
  -H "Authorization: Bearer YOUR_ADMIN_TOKEN"
```

Check logs in Render dashboard to monitor progress.

## Accessing the App

Once deployed, share this link with team managers:

```
https://your-app.onrender.com?key=YOUR_ACCESS_TOKEN
```

Or they can set a cookie in their browser's developer console:
```javascript
document.cookie = "access_token=YOUR_ACCESS_TOKEN; path=/; max-age=31536000"
```

Then access: `https://your-app.onrender.com`

## Project Structure

```
swansea_harriers_project/
├── app/
│   ├── __init__.py          # Flask app factory
│   ├── database.py          # Database layer (SQLite/Postgres)
│   ├── middleware.py        # Authentication middleware
│   ├── routes.py            # API endpoints
│   ├── scraper.py           # Power of 10 scraper
│   └── utils.py             # Helper functions
├── power_of_10/             # Power of 10 API library
│   ├── athletes.py
│   ├── rankings.py
│   └── results.py
├── templates/               # HTML templates
│   └── index.html
├── static/                  # CSS, JS assets
│   └── css/
│       └── styles.css
├── tests/                   # Unit tests
├── data/                    # SQLite database (local only)
├── .env.example             # Environment variables template
├── requirements.txt         # Python dependencies
├── Dockerfile               # Docker configuration
├── render.yaml              # Render deployment config
├── Makefile                 # Dev convenience commands
└── README.md                # This file
```

## Development Workflow

### Run development server
```bash
make dev
```

### Run scraper manually
```bash
make scrape
```

### Run tests
```bash
make test
```

### Build Docker image
```bash
make docker-build
```

### Clean up generated files
```bash
make clean
```

## Configuration

All configuration is done via environment variables (`.env` file locally, Render dashboard in production).

### Required Variables

- `DATABASE_URL`: Database connection string (auto-set by Render)
- `ACCESS_TOKEN`: Token for accessing all GET endpoints
- `ADMIN_TOKEN`: Token for triggering manual scraper refresh

### Optional Variables

- `SCRAPE_CLUBS`: Club name to scrape (default: "Swansea Harriers")
- `RECENT_MONTHS`: Window for recent best calculation (default: 12)
- `ACTIVE_YEARS`: Years threshold for active flag (default: 5)
- `FLASK_ENV`: `development` or `production`
- `FLASK_DEBUG`: `True` or `False`

## Known Limitations

1. **Power of 10 Reliability**: The scraper depends on Power of 10's HTML structure. If they change their website, the scraper may break.

2. **Rate Limiting**: The scraper includes polite delays and retries, but very large club rosters may hit rate limits. The scraper will log warnings.

3. **Event Classification**: Some performances may be misclassified if the event name on Power of 10 is unusual. Check logs for warnings.

4. **Free Tier Limits** (Render):
   - Database: 1 GB storage
   - Web service: Spins down after 15 min inactivity (cold start: ~30s)
   - 750 hours/month free (enough for one service)

5. **Scraping Time**: Initial full scrape takes 5-15 minutes depending on roster size. Subsequent scrapes are faster due to caching.

## Troubleshooting

### Local Development

**Problem**: `Import "flask" could not be resolved`
**Solution**: Activate your virtual environment and run `make install`

**Problem**: Database errors
**Solution**: Run `make init-db` to create tables

**Problem**: No data showing
**Solution**: Run `make scrape` to populate database

### Production

**Problem**: 401 Unauthorized
**Solution**: Check your ACCESS_TOKEN is correct and properly passed

**Problem**: Scraper not running
**Solution**: Check cron job logs in Render dashboard. Verify ADMIN_TOKEN is set.

**Problem**: Slow cold starts
**Solution**: This is normal on Render's free tier. Consider upgrading to paid tier for instant startups.

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

## License

This project is licensed under the MIT License - see the LICENSE file for details.

## Support

For issues or questions:
- Open an issue on GitHub
- Contact the maintainer

## Acknowledgments

- Power of 10 (thepowerof10.info) for providing the data
- Swansea Harriers Athletic Club
- All contributors
