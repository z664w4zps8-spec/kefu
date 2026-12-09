"""Step-7 pipeline: route first, then decide whether retrieval may run.

This is the integration point step 8 plugs into. Keeping it tiny on purpose:
the only job here is to guarantee that a 前置闸门 plan never reaches the
retriever, and that every turn carries an auditable plan forward.

``retriever`` is injected so the acceptance run can pass a spy that records (or
forbids) calls. In production it would be the Milvus + Elasticsearch alias from
step 6.
"""
from __future__ import annotations

from . import router, policy


class RetrievalForbidden(RuntimeError):
    pass


def handle(query: str, history: list[dict] | None = None, retriever=None) -> dict:
    history = history or []
    plan = router.route(query, history)

    if plan["must_stop_before_retrieval"]:
        reply = policy.compose(plan, query, history)
        return {"query": query, "plan": plan, "retrieval_called": False,
                "retrieval": [], "reply": reply}

    retrieval = []
    if retriever is not None:
        retrieval = retriever(query, plan)
    reply = policy.compose(plan, query, history)
    return {"query": query, "plan": plan, "retrieval_called": retriever is not None,
            "retrieval": retrieval, "reply": reply}


def handle_strict(query: str, history: list[dict] | None = None) -> dict:
    """Same flow, but retrieval raises if a gated route ever reaches it.

    Used by the acceptance run so a future refactor that calls retrieval too
    early fails loudly instead of silently returning an answer.
    """
    def forbidden_retriever(_query: str, plan: dict):
        raise RetrievalForbidden(f"retrieval reached for gated route {plan['route']}")

    return handle(query, history, forbidden_retriever)
