# Cart API Bug Fix Challenge

A FastAPI e-commerce cart service with 5 deliberate bugs.

## Setup

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

pytest tests/ -v      # should FAIL initially
uvicorn app.main:app --reload  # start server
```

## Endpoints

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/products` | No | List products |
| GET | `/cart` | Bearer | Get your cart |
| POST | `/cart/items` | Bearer | Add item |
| DELETE | `/cart/items/{id}` | Bearer | Remove item |
| POST | `/cart/discount` | Bearer | Apply discount code |
| POST | `/cart/confirm` | ??? | Confirm order |

## Task

Find and fix all 5 bugs in `app/main.py` so that `pytest tests/ -v` passes completely.

Each bug is marked with a `# BUG-N` comment and a `# FIXME` hint.

**Hints:** The bugs cover: thread safety/race conditions, missing validation,
business logic ordering, missing recalculation, and authentication.
