# PhD Opportunity Finder - Docker Setup

## Quick Start

### 1. Setup
```bash
cd phd_docker

# Create .env file from template
cp .env.example .env

# Edit .env with your Gmail credentials
nano .env
```

### 2. Configure Gmail App Password
1. Go to https://myaccount.google.com/apppasswords
2. Create an app password for "Mail"
3. Add it to `.env` as `SENDER_PASSWORD`

### 3. Test Run (one-time)
```bash
docker-compose run --rm phd-search
```

### 4. Start Scheduler (runs Mon & Thu at 9 AM)
```bash
docker-compose up -d phd-scheduler
```

### 5. View Logs
```bash
# Docker logs
docker-compose logs -f phd-scheduler

# Application logs
cat data/phd_search.log
```

### 6. Check Database
```bash
docker-compose run --rm phd-search sqlite3 /app/data/phd_opportunities.db "SELECT COUNT(*) FROM opportunities;"
```

## Files

```
phd_docker/
├── Dockerfile
├── docker-compose.yml
├── .env.example
├── .env              # Your credentials (create from .env.example)
├── config.py         # Search keywords config
├── phd_search.py     # Main script
├── requirements.txt
└── data/             # Created automatically
    ├── phd_opportunities.db
    └── phd_search.log
```

## Commands

| Action | Command |
|--------|---------|
| Test run | `docker-compose run --rm phd-search` |
| Start scheduler | `docker-compose up -d phd-scheduler` |
| Stop scheduler | `docker-compose down` |
| View logs | `docker-compose logs -f` |
| Rebuild | `docker-compose build --no-cache` |
| Force run now | `docker-compose run --rm phd-search` |

## Customization

Edit `config.py` to change:
- Search keywords (CORE_FIELDS, QUALIFIERS)
- Number of results per search (MAX_RESULTS_PER_TERM)

## Troubleshooting

**No emails received?**
- Check `.env` credentials
- Check `data/phd_search.log` for errors
- Verify Gmail App Password (not regular password)

**No results found?**
- Some sites may block requests
- Check `data/phd_search.log` for specific errors

**Container won't start?**
- Run `docker-compose build --no-cache`
- Check Docker logs: `docker-compose logs`
