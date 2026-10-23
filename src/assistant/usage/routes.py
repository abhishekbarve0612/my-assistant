"""Spending limits and today's usage. Amounts cross the API as decimal USD strings."""

from fastapi import APIRouter, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, field_validator

from assistant.identity.routes import Owner
from assistant.usage.costs import as_csv, cost_report
from assistant.usage.pricing import PRICE_SOURCE, PRICES_AS_OF, format_usd, parse_usd
from assistant.usage.service import BudgetService


class PatchBudgets(BaseModel):
    session_limit_usd: str
    day_limit_usd: str
    request_id: str = Field(min_length=1, max_length=128)

    @field_validator("session_limit_usd", "day_limit_usd")
    @classmethod
    def _positive_usd(cls, value: str) -> str:
        if parse_usd(value) <= 0:
            raise ValueError("a spending limit must be greater than zero")
        return value


def budgets(request: Request) -> BudgetService:
    return request.app.state.services.budgets


def _limits_json(limits: dict | None) -> dict:
    return {
        "session_limit_usd": format_usd(limits["session_limit_microusd"]) if limits else None,
        "day_limit_usd": format_usd(limits["day_limit_microusd"]) if limits else None,
    }


router = APIRouter()


@router.get("/budgets")
def get_budgets(ctx: Owner, request: Request) -> dict:
    return _limits_json(budgets(request).get_limits(ctx))


@router.patch("/budgets")
def patch_budgets(body: PatchBudgets, ctx: Owner, request: Request) -> dict:
    limits = budgets(request).set_limits(
        ctx,
        session_microusd=parse_usd(body.session_limit_usd),
        day_microusd=parse_usd(body.day_limit_usd),
        request_id=body.request_id,
    )
    return _limits_json(limits)


@router.get("/usage/traces")
def get_traces(ctx: Owner, request: Request, days: int = 7) -> dict:
    """Where tokens go: totals per role or policy, and the latest turns and jobs."""
    return request.app.state.services.traces.report(ctx, days=max(1, min(days, 90)))


@router.get("/usage/costs")
def get_costs(ctx: Owner, request: Request, days: int = 30, format: str = "json"):
    """Spend per day, model and tier from every traced call; `format=csv` downloads it."""
    report = cost_report(
        request.app.state.db, request.app.state.clock, ctx, days=max(1, min(days, 366))
    )
    if format == "csv":
        return PlainTextResponse(
            as_csv(report),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="assistant-costs.csv"'},
        )
    return report


@router.get("/usage")
def get_usage(ctx: Owner, request: Request) -> dict:
    summary = budgets(request).day_summary(ctx)
    return {
        "day": summary["day"],
        "day_limit_usd": format_usd(summary["day_limit_microusd"]),
        "committed_usd": format_usd(summary["committed_microusd"]),
        "observed_usd": format_usd(summary["observed_microusd"]),
        "held_usd": format_usd(summary["held_microusd"]),
        "in_flight_usd": format_usd(summary["in_flight_microusd"]),
        "missing_usage_count": summary["missing_usage_count"],
        "discrepancies": [
            {**d, "overage_usd": format_usd(d["overage_microusd"])}
            for d in summary["discrepancies"]
        ],
        "price_as_of": PRICES_AS_OF,
        "price_source": PRICE_SOURCE,
    }
