"""RAG pages: a chat to ask questions (members), each answer's trace (owner), sources.

Asking needs a signed-in member and a CSRF token, and is limited per hour, so a
public demo cannot run up the model bill. Import is not a web route at all.
"""

import re

from fastapi import APIRouter, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app import security
from app.features.accounts import _page
from app.rag import pipeline, store

router = APIRouter()

HOURLY_LIMIT = 20
MAX_QUESTION = 300
CITE = re.compile(r"\[([SG]\d+)\]")
SUGGESTIONS = (
    "What are common diabetes symptoms?",
    "What is the difference between type 1 and type 2 diabetes?",
    "Which complications are linked to high blood sugar?",
)


def _sources_by_id(trace: dict) -> dict:
    """S1, S2… and G1, G2… mapped to the page each one came from."""
    found = {}
    for number, passage in enumerate(trace.get("passages") or [], start=1):
        found[f"S{number}"] = {"title": passage["title"], "url": passage["url"]}
    for number, fact in enumerate(trace.get("facts") or [], start=1):
        found[f"G{number}"] = {"title": fact["title"], "url": fact["url"]}
    return found


def message(record: dict) -> dict:
    """One saved answer, split into text and citation links for a chat bubble."""
    known = _sources_by_id(record["trace"])
    parts = []
    for piece in CITE.split(record["answer"]):
        if piece in known:
            parts.append({"cite": piece, **known[piece]})
        elif piece:
            parts.append({"text": piece})
    cited = (record["trace"].get("citations") or {}).get("cited", [])
    sources, seen = [], set()
    for cite in cited:
        if cite in known and known[cite]["url"] not in seen:
            seen.add(known[cite]["url"])
            sources.append({"cite": cite, **known[cite]})
    return {
        "id": record["id"],
        "question": record["question"],
        "outcome": record["outcome"],
        "parts": parts,
        "sources": sources,
    }


def _chat(request: Request, user, status: int = 200, **extra):
    """The chat page: the member's conversation so far, or a welcome."""
    settings = request.app.state.settings
    conversation = (
        [message(record) for record in store.user_queries(settings, user["id"])]
        if user
        else []
    )
    return _page(
        request,
        "rag.html",
        status,
        user=user,
        sources=store.summary(settings),
        conversation=conversation,
        suggestions=SUGGESTIONS,
        max_question=MAX_QUESTION,
        **extra,
    )


def _services(request: Request):
    """The embedder and chat model, created on first use and then reused."""
    state = request.app.state
    if state.rag_embedder is None:
        state.rag_embedder = state.rag_factory["embedder"]()
    if state.rag_model is None:
        state.rag_model = state.rag_factory["model"]()
    return state.rag_embedder, state.rag_model


@router.get("/rag", include_in_schema=False)
def rag_home(request: Request):
    """The chat: past questions and answers, and a box to ask the next one."""
    return _chat(request, security.authenticate(request))


@router.post("/rag/ask", include_in_schema=False)
def rag_ask(request: Request, question: str = Form(""), csrf_token: str = Form("")):
    """Run one question through retrieval and generation, then show it in the chat."""
    security.require_csrf(request, csrf_token)
    user = security.authenticate(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    settings = request.app.state.settings
    question = question.strip()
    if not 3 <= len(question) <= MAX_QUESTION:
        return _chat(
            request,
            user,
            422,
            draft=question,
            error=f"Ask a question between 3 and {MAX_QUESTION} characters.",
        )
    if store.recent_count(settings, user["id"], 3600) >= HOURLY_LIMIT:
        return _chat(
            request,
            user,
            429,
            draft=question,
            error=f"You've asked {HOURLY_LIMIT} questions this hour. Try again later.",
        )
    try:
        embedder, model = _services(request)
        trace_id = pipeline.ask(settings, question, embedder, model, user["id"])
    except Exception:  # pylint: disable=broad-exception-caught
        # Provider errors can include request details; never echo them to visitors.
        return _chat(
            request,
            user,
            503,
            draft=question,
            error="The answer service is unavailable right now. Please try again.",
        )
    return RedirectResponse(f"/rag#m-{trace_id}", status_code=303)


@router.get("/rag/trace/{trace_id}", include_in_schema=False)
def rag_trace(request: Request, trace_id: str):
    """Show one answer with everything retrieved for it, to its owner only."""
    user = security.authenticate(request)
    if user is None:
        return RedirectResponse("/login", status_code=303)
    record = store.query(request.app.state.settings, trace_id)
    if record is None or record["user_id"] != user["id"]:
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return _page(request, "rag_trace.html", user=user, record=record)


@router.get("/rag/sources", include_in_schema=False)
def rag_sources(request: Request):
    """Public import record: every source, its counts and a sample representation."""
    settings = request.app.state.settings
    rows = store.chunks(settings)
    sample = rows[0] if rows else None
    return _page(
        request,
        "rag_sources.html",
        sources=store.summary(settings),
        sample=sample,
        dimensions=len(sample["embedding"]) if sample else 0,
        preview=(
            [round(value, 4) for value in sample["embedding"][:8]] if sample else []
        ),
        edges=store.edges(settings)[:12],
    )


@router.get("/api/rag/sources")
def api_rag_sources(request: Request) -> dict:
    """The same import record as JSON."""
    return {"sources": store.summary(request.app.state.settings)}
