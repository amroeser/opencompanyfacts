"""Decision support (AI-DSS after Röser 2026): questionnaire, risk metrics, hedging coverage, scores, report.

Method and limits: docs/methods/decision-support.md. Teaching tool; no investment advice; not a MiFID II assessment.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.db import connect
from app.dss import profile as prof
from app.dss import report
from app.main import _company_id

router = APIRouter(tags=["decision support"])
Profile = Literal["averse", "neutral", "seeking"]


class Answers(BaseModel):
    tolerance: list[int] = Field(min_length=5, max_length=5, description="five answers, each 1, 3 or 5")
    willingness: list[int] = Field(min_length=5, max_length=5, description="five answers, each 1, 3 or 5")


@router.get("/v1/decision-support/questionnaire")
def questionnaire():
    """Risk-profile questions (risk tolerance and risk willingness, five each, answers 1/3/5) and thresholds."""
    return prof.questionnaire()


@router.post("/v1/decision-support/profile")
def score_profile(a: Answers):
    """Score answers into a profile. Stateless: nothing is stored. The web app computes the same thing in the browser."""
    try:
        return prof.compute(a.tolerance, a.willingness)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


def _run(key: str, profile: str, llm: bool, byok: dict | None = None) -> dict:
    with connect() as conn:
        cid = _company_id(conn, key)
        return report.build(conn, cid, profile, use_llm=llm, byok=byok)


@router.get("/v1/companies/{key}/decision-support")
async def decision_support(request: Request, key: str, profile: Profile = "neutral",
                           llm: bool = Query(False, description="add the optional LLM summary")):
    """Full decision-support result: category scores (0-100), weighted total for the profile, risk fit,
    category outputs with sources, EGARCH VaR and backtest, hedging coverage with report passages, sentiment."""
    from app.ai import byok_from_headers

    # a personal AI key (X-AI-Key, browser only) is passed through for the summary and never stored
    return await run_in_threadpool(_run, key, profile, llm, byok_from_headers(request.headers) if llm else None)
