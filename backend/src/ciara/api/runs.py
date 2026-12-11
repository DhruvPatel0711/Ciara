import asyncio
import json
from contextvars import ContextVar

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..db import RunEvent, SessionLocal

router = APIRouter(prefix="/api/runs", tags=["runs"])

TERMINAL = {"complete", "failed", "cancelled"}
STREAM_LIMIT_S = 600  # a stream left open (e.g. on a plan nobody approves) closes after 10 min; the client reconnects
current_run: ContextVar[str | None] = ContextVar("current_run", default=None)  # set while a plan runs, so the engine cores can report steps


def emit(run_id: str | None, state: str, message: str | None = None, pct: int | None = None) -> None:
    """Append one state to a run's log. Own session and commit, so a stream sees it at once even mid-request."""
    if not run_id:
        return
    with SessionLocal() as s:
        s.add(RunEvent(run_id=run_id, state=state, message=message, pct=pct))
        s.commit()


def step(state: str, message: str | None = None) -> None:
    """Report a step of the run the current request is executing, if any."""
    emit(current_run.get(), state, message)


def view(e: RunEvent) -> dict:
    return {"seq": e.id, "state": e.state, "message": e.message, "pct": e.pct, "at": e.at.isoformat()}


def events_after(run_id: str, after: int) -> list[RunEvent]:
    with SessionLocal() as s:
        return list(s.scalars(select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.id > after).order_by(RunEvent.id)))


@router.get("/{run_id}/events")
async def stream_events(run_id: str, request: Request):
    """Server-sent events: one `data:` line per state, in order; the stream ends after complete, failed or cancelled."""
    if not events_after(run_id, 0):
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "No such run"})
    after = int(request.headers.get("last-event-id") or 0)  # EventSource resumes where it left off after a reconnect

    async def gen():
        nonlocal after
        waited = 0.0
        while waited < STREAM_LIMIT_S:
            for e in events_after(run_id, after):
                after = e.id
                yield f"id: {e.id}\nevent: state\ndata: {json.dumps(view(e))}\n\n"
                if e.state in TERMINAL:
                    return
            if await request.is_disconnected():
                return
            await asyncio.sleep(0.25)
            waited += 0.25

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})
