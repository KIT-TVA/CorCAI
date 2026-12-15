"""HTTP routes for the WebCorC Python backend."""

from fastapi import FastAPI

from .schemas import StrategistInvocationRequest, StrategyResponse
from .strategist import StrategistAgent

app = FastAPI(title="WebCorC Python backend", version="1.0.0")
strategist_agent = StrategistAgent()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post(
    "/strategist",
    response_model=StrategyResponse,
    response_model_exclude_none=True,
    response_model_exclude_defaults=True,
)
def create_strategy(request: StrategistInvocationRequest) -> StrategyResponse:
    return strategist_agent.run(request)
