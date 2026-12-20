"""Qualitative analysis of a company, prepared ahead and cached by evidence hash.

Level 1 (no AI): passages from stored reports, facts from stored tables, fixed checks and named gaps. Nothing is judged or invented.
Level 2 (optional, AI): German prose over the same evidence; every sentence is bound to evidence ids and checked (app.qualitative.ai).

    python -m app.qualitative run [--limit N] [--company SLUG]   prepare and store what changed
    python -m app.qualitative show SLUG                          build one company, print it, write nothing
    python -m app.qualitative coverage                           which chapters have evidence, over all stored companies
"""
