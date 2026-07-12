"""Distributed best-of-N orchestration: a thin custom work queue (Redis or in-memory),
workers with lease heartbeats, and a controller that fans out N attempts per unit with
failure recovery, budgets, and solve-time-only selection."""
