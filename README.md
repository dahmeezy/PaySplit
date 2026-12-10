# PaySplit API

Backend for PaySplit, a fintech app that automatically splits a user's
incoming salary into savings and transfers to other people, based on rules
the user defines. Built as the Talent Nation backend assessment.

**Status:** work in progress. Currently done: project setup and health check.

## Tech stack

- Python [version, see pyproject.toml]
- FastAPI
- PostgreSQL via psycopg
- uv for dependency management

## Setup

### 1. Prerequisites

- Python [version]
- [uv](https://docs.astral.sh/uv/)
- A running PostgreSQL database (local or hosted)

### 2. Install dependencies

```bash
uv sync
```

### 3. Configure environment variables

Copy the example file and fill in your own values:

```bash
# Windows (PowerShell)
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

| Variable       | Description                                   |
| -------------- | --------------------------------------------- |
| `DATABASE_URL` | PostgreSQL connection string for your database |

`.env` is ignored by Git. Never commit real credentials.

### 4. Run the server

```bash
uv run python -m fastapi dev app/main.py
```

The API runs at `http://127.0.0.1:8000`. Interactive docs are at
`http://127.0.0.1:8000/docs`.

## Endpoints

| Method | Path      | Description                                     |
| ------ | --------- | ----------------------------------------------- |
| GET    | `/health` | Returns 200 if the server and database are up, 503 if the database is unreachable |

## Project structure

```
app/
  main.py        # app entry point and routes
  core/
    config.py    # reads environment variables
    database.py  # database connection and health check
    security.py  # (coming soon)
```
