# Intelligent Parser and Aggregator of Public Procurement Tenders

Graduation project. The system collects tender announcements from Kazakhstani e-procurement platforms (Goszakup open-data API and zakup.sk.kz), filters them by key parameters and ranks a supplier's offers against tender lots using lexical (BM25) and semantic (multilingual embeddings) text similarity.

## Team

| Member | Responsibilities |
|---|---|
| Aslan Muratov | Data collection, storage schema and de-duplication, scheduling, Docker and CI |
| Alisher Akhmet | Matching component, evaluation script and metrics, web interface and alerts |

## Planned stack

Python, FastAPI, PostgreSQL (full-text search), APScheduler/Celery, React, Docker, GitHub Actions.

## Status

Prior work: none; all work started in the course.

## Documentation

- `docs/ai-log.md` — AI use log with key prompts.
