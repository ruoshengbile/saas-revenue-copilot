#!/usr/bin/env python3
"""Minimal main agent that routes Text2SQL and data-analysis requests."""

from __future__ import annotations

import argparse
import operator
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, Callable, Protocol, TypedDict

from langgraph.graph import END, START, StateGraph

from agent.analysis.data_analysis import (
    data_analysis_tool,
    format_analysis_result,
)
from agent.analysis.anomaly import DEFAULT_END_DATE, DEFAULT_REGION, DEFAULT_START_DATE
from agent.analysis.attribution import DEFAULT_BASELINE_DATE, DEFAULT_CURRENT_DATE
from agent.context import ConversationContextManager
from agent.verification import verify_turn


ISO_DATE_RE = re.compile(r"\b20\d{2}-\d{2}-\d{2}\b")
HORIZON_RE = re.compile(
    r"(?:next|future|未来|接下来)?\s*(\d+)\s*(?:month|months|个月)",
    re.IGNORECASE,
)
SOURCE_RE = re.compile(
    r"\b(?:from|in|using)\s+(?:the\s+)?(?:data\s+)?source\s+"
    r"([a-z0-9_-]+)",
    re.IGNORECASE,
)
REGION_SCAN_RE = re.compile(
    r"\b(?:all|every|cross|across)\s+regions?\b|"
    r"\bregion[- ]wide\b|所有区域|全部区域|跨区域|每个区域",
    re.IGNORECASE,
)
REGIONS = ("APAC", "North America", "Europe", "LATAM")
FOLLOW_UP_RE = re.compile(
    r"^(?:and|also|then|what about|how about|why|same|by)\b|^[它这那再还]",
    re.IGNORECASE,
)
CONTINUATION_RE = re.compile(
    r"\b(?:continue|resume|missing|remaining|unfinished)\b"
    r"|继续|剩余|遗漏|未完成|还没",
    re.IGNORECASE,
)


class MainAgentState(TypedDict, total=False):
    question: str
    request_id: str
    thread_id: str
    user_id: str
    long_term_memory: str
    access_policy: dict[str, Any]
    route: str
    route_reason: str
    effective_question: str
    analysis_request: dict[str, Any]
    analysis_result: dict[str, Any]
    analysis_requests: list[dict[str, Any]]
    analysis_results: list[dict[str, Any]]
    text2sql_result: dict[str, Any]
    verification_result: dict[str, Any]
    answer: str
    status: str
    error: str
    conversation_context: dict[str, Any]
    history: Annotated[list[dict[str, Any]], operator.add]


@dataclass(frozen=True)
class RouteDecision:
    route: str
    reason: str
    analysis_request: dict[str, Any] | None = None
    effective_question: str | None = None
    analysis_requests: tuple[dict[str, Any], ...] = ()


class IntentRouter(Protocol):
    def route(
        self,
        question: str,
        context: dict[str, Any] | None = None,
    ) -> RouteDecision:
        """Classify one user question."""


class RuleBasedIntentRouter:
    """Reproducible router for the portfolio MVP.

    Text2SQL remains the default. Analysis routing requires an explicit
    analysis intent so a normal data-retrieval question is not sent into an
    analysis workflow by a broad keyword such as "churn" or "MRR".
    """

    def route(
        self,
        question: str,
        context: dict[str, Any] | None = None,
    ) -> RouteDecision:
        """Select the next graph node or classify the user intent."""
        normalized = question.strip()
        if not normalized:
            return RouteDecision("unsupported", "The question is empty.")
        rendered_context = str((context or {}).get("rendered", "")).strip()
        effective_question = normalized
        if rendered_context and FOLLOW_UP_RE.search(normalized):
            effective_question = (
                f"Prior conversation context:\n{rendered_context}\n\n"
                f"Current follow-up question: {normalized}"
            )
        current_dates = ISO_DATE_RE.findall(normalized)
        dates = current_dates or ISO_DATE_RE.findall(effective_question)

        if CONTINUATION_RE.search(normalized):
            missing_requests = self._missing_analysis_requests(
                normalized,
                context,
            )
            if missing_requests:
                return RouteDecision(
                    "data_analysis",
                    "The follow-up resumes analyses that did not complete.",
                    missing_requests[0],
                    effective_question,
                    missing_requests,
                )

        actions = self._find_analysis_actions(effective_question)
        if (
            "anomaly" in actions
            and REGION_SCAN_RE.search(effective_question)
        ):
            actions[actions.index("anomaly")] = "anomaly_scan"
        if actions:
            requests = tuple(
                self._build_analysis_request(
                    action,
                    normalized,
                    effective_question,
                    dates,
                )
                for action in actions
            )
            return RouteDecision(
                "data_analysis",
                self._analysis_reason(actions),
                requests[0],
                effective_question,
                requests,
            )

        return RouteDecision(
            "text2sql",
            "The question requests data rather than a configured analysis.",
            effective_question=effective_question,
        )

    @staticmethod
    def _find_analysis_actions(question: str) -> list[str]:
        """Return unique analysis actions in their first-mentioned order."""
        lowered = question.lower()
        patterns = {
            "forecast": (
                r"\bforecast(?:ing|ed|s)?\b|\bpredict(?:ion|ed|s)?\b|"
                r"\bprojection\b"
            ),
            "anomaly": (
                r"\banomal(?:y|ies|ous)?\b|\boutlier\b|\bspike\b|\bsudden\b"
            ),
            "attribution": (
                r"\battribut(?:e|ed|ion|ional)?\b|\broot cause\b|"
                r"\bdrill.?down\b|\bdriver\b|\bcontributed\b|"
                r"(?:explain|understand).{0,80}mrr.{0,80}"
                r"(?:drop|declin|fall)|"
                r"(?:why|reason|cause).{0,80}mrr.{0,80}"
                r"(?:drop|declin|fall|down)"
            ),
        }
        matches: list[tuple[int, str]] = []
        for action, pattern in patterns.items():
            match = re.search(pattern, lowered)
            if match:
                matches.append((match.start(), action))
        for pattern, action in (
            (r"预测|未来.*mrr|mrr.*未来", "forecast"),
            (r"异常|突增|突降|离群", "anomaly"),
            (r"归因|贡献|主要驱动|为什么.*(?:下降|减少)", "attribution"),
        ):
            match = re.search(pattern, question)
            if match:
                matches.append((match.start(), action))

        ordered: list[str] = []
        for _, action in sorted(matches, key=lambda item: item[0]):
            if action not in ordered:
                ordered.append(action)
        return ordered

    @staticmethod
    def _build_analysis_request(
        action: str,
        normalized: str,
        effective_question: str,
        dates: list[str],
    ) -> dict[str, Any]:
        """Build one validated request from the action and its parameters."""
        lowered = effective_question.lower()
        request: dict[str, Any] = {
            "action": action,
            "reasoning": effective_question,
            "source_id": "saas_sqlite",
        }
        source_match = SOURCE_RE.search(effective_question)
        if source_match:
            request["source_id"] = source_match.group(1).lower()
        if action == "forecast":
            match = HORIZON_RE.search(normalized) or HORIZON_RE.search(
                effective_question
            )
            request["horizon"] = int(match.group(1)) if match else 3
        elif action in {"anomaly", "anomaly_scan"}:
            request.update(
                {
                    "frequency": (
                        "daily"
                        if re.search(r"daily|day by day|日度|每天", lowered)
                        else "monthly"
                    ),
                    "start_date": DEFAULT_START_DATE,
                    "end_date": DEFAULT_END_DATE,
                    "detection_start": dates[0] if len(dates) >= 2 else None,
                    "detection_end": dates[1] if len(dates) >= 2 else None,
                }
            )
            if action == "anomaly":
                request["region"] = next(
                    (
                        candidate
                        for candidate in REGIONS
                        if candidate.lower() in lowered
                    ),
                    DEFAULT_REGION,
                )
        elif action == "attribution":
            dimensions = [
                dimension
                for dimension, terms in (
                    ("plan", ("plan", "套餐")),
                    ("region", ("region", "地区", "区域")),
                    (
                        "sales_rep",
                        ("sales rep", "representative", "销售", "客户经理"),
                    ),
                )
                if any(term in lowered for term in terms)
            ] or ["plan", "region", "sales_rep"]
            request.update(
                {
                    "baseline_date": (
                        dates[0] if len(dates) >= 2 else DEFAULT_BASELINE_DATE
                    ),
                    "current_date": (
                        dates[1] if len(dates) >= 2 else DEFAULT_CURRENT_DATE
                    ),
                    "dimensions": dimensions,
                }
            )
        return request

    @staticmethod
    def _analysis_reason(actions: list[str]) -> str:
        """Describe one or more requested deterministic analyses."""
        if len(actions) == 1:
            return {
                "forecast": "The question asks for a forward-looking MRR forecast.",
                "anomaly": "The question asks to detect an anomalous time period.",
                "anomaly_scan": (
                    "The question asks to scan churn anomalies across regions."
                ),
                "attribution": (
                    "The question asks for root-cause or contribution attribution."
                ),
            }[actions[0]]
        return (
            "The question requests multiple ordered analyses: "
            + ", ".join(actions)
            + "."
        )

    @staticmethod
    def _missing_analysis_requests(
        question: str,
        context: dict[str, Any] | None,
    ) -> tuple[dict[str, Any], ...]:
        """Recover failed actions and their parameters from the latest analysis turn."""
        turns = (context or {}).get("recent_turns", [])
        latest_analysis_turn = next(
            (
                turn
                for turn in reversed(turns)
                if isinstance(turn, dict)
                and isinstance(turn.get("analysis_actions"), list)
                and turn.get("analysis_actions")
            ),
            None,
        )
        if not latest_analysis_turn:
            return ()
        requests: list[dict[str, Any]] = []
        for action in latest_analysis_turn["analysis_actions"]:
            if not isinstance(action, dict) or action.get("status") != "error":
                continue
            request = dict(action.get("request") or {})
            if not request.get("action"):
                request["action"] = action.get("action", "")
            original_reasoning = str(request.get("reasoning", "")).strip()
            request["reasoning"] = (
                f"{original_reasoning}\n\nCurrent continuation: {question}"
            ).strip()
            if request.get("action"):
                requests.append(request)
        return tuple(requests)


def build_agent_graph(
    *,
    text2sql_graph: Any | None = None,
    text2sql_factory: Callable[[], Any] | None = None,
    analysis_tool: Any = data_analysis_tool,
    router: IntentRouter | None = None,
    checkpointer: Any | None = None,
    context_manager: ConversationContextManager | None = None,
):
    """Build the main graph without requiring a provider for analysis routes."""

    intent_router = router or RuleBasedIntentRouter()
    conversation_context = context_manager or ConversationContextManager()
    cached_text2sql_graph = text2sql_graph

    def route_request(state: MainAgentState) -> dict[str, Any]:
        """Build context, classify the question and prepare its route."""
        try:
            context_snapshot = conversation_context.build(
                state.get("history", [])
            )
            decision = intent_router.route(
                state.get("question", ""),
                context=context_snapshot.to_dict(),
            )
        except Exception as error:  # noqa: BLE001 - return a clean routing failure
            return {
                "route": "unsupported",
                "route_reason": "The router failed.",
                "status": "error",
                "error": f"Routing failed: {type(error).__name__}: {error}",
                "answer": f"ERROR: routing failed: {error}",
            }
        return {
            "route": decision.route,
            "route_reason": decision.reason,
            "analysis_request": decision.analysis_request or {},
            "analysis_requests": list(
                decision.analysis_requests
                or (
                    (decision.analysis_request,)
                    if decision.analysis_request
                    else ()
                )
            ),
            "effective_question": decision.effective_question
            or state.get("question", ""),
            "conversation_context": context_snapshot.to_dict(),
        }

    def run_data_analysis(state: MainAgentState) -> dict[str, Any]:
        """Execute ordered deterministic analysis actions with isolated failures."""
        requests = [
            dict(request)
            for request in state.get("analysis_requests", [])
            if isinstance(request, dict)
        ]
        if not requests and state.get("analysis_request"):
            requests = [dict(state["analysis_request"])]
        policy = state.get("access_policy") or {}
        results: list[dict[str, Any]] = []
        for analysis_request in requests:
            action = str(analysis_request.get("action", ""))
            reasoning = str(analysis_request.get("reasoning", ""))
            analysis_request["reasoning"] = conversation_context.attach_memory(
                reasoning,
                state.get("long_term_memory", ""),
            )
            try:
                permission_error = _analysis_permission_error(
                    analysis_request,
                    policy,
                )
                if permission_error:
                    raise PermissionError(permission_error)
                if (
                    action == "anomaly_scan"
                    and not analysis_request.get("regions")
                    and policy.get("allowed_regions") is not None
                ):
                    analysis_request["regions"] = sorted(
                        policy["allowed_regions"]
                    )
                result = analysis_tool.invoke(analysis_request)
                if not isinstance(result, dict):
                    raise TypeError("data_analysis must return a dictionary")
                result = dict(result)
                result.setdefault("action", action)
            except Exception as error:  # noqa: BLE001 - isolate each action
                result = {
                    "status": "error",
                    "tool": "data_analysis",
                    "action": action,
                    "request": analysis_request,
                    "error": (
                        "Data analysis tool failed: "
                        f"{type(error).__name__}: {error}"
                    ),
                }
            result.setdefault("status", "success")
            results.append(result)

        status = _aggregate_analysis_status(results)
        errors = [
            f"{result.get('action', 'analysis')}: {result.get('error', '')}"
            for result in results
            if result.get("status") == "error"
        ]
        return {
            "analysis_requests": requests,
            "analysis_results": results,
            "analysis_request": requests[0] if requests else {},
            "analysis_result": results[0] if results else {},
            "status": status,
            "error": "; ".join(errors),
            "answer": _format_analysis_results(results),
        }

    def run_text2sql(state: MainAgentState) -> dict[str, Any]:
        """Invoke the Text2SQL graph with bounded conversation context."""
        nonlocal cached_text2sql_graph
        if cached_text2sql_graph is None and text2sql_factory is not None:
            try:
                cached_text2sql_graph = text2sql_factory()
            except Exception as error:  # noqa: BLE001 - provider setup can fail
                message = f"Text2SQL unavailable: {type(error).__name__}: {error}"
                return {
                    "status": "error",
                    "error": message,
                    "answer": f"ERROR: {message}",
                }
        if cached_text2sql_graph is None:
            message = "Text2SQL graph is not configured."
            return {
                "status": "error",
                "error": message,
                "answer": f"ERROR: {message}",
            }

        from agent.minimal_text2sql import format_result

        question = state.get(
            "effective_question",
            state.get("question", ""),
        )
        result = cached_text2sql_graph.invoke(
            {
                "question": conversation_context.attach_memory(
                    question,
                    state.get("long_term_memory", ""),
                ),
                "request_id": state.get("request_id", ""),
                "user_id": state.get("user_id", "default"),
                "thread_id": state.get("thread_id", ""),
                "access_policy": state.get("access_policy") or {},
            }
        )
        status = (
            "success"
            if result.get("execution_status") == "success"
            else "error"
        )
        return {
            "text2sql_result": result,
            "status": status,
            "error": str(result.get("error", "")),
            "answer": format_result(result),
        }

    def unsupported(state: MainAgentState) -> dict[str, Any]:
        """Return a clear fallback for unsupported requests."""
        error = state.get("error", "")
        return {
            "status": state.get("status", "unsupported"),
            "error": error,
            "answer": state.get(
                "answer",
                "I can answer database questions or run forecast, anomaly and "
                "MRR attribution analyses.",
            ),
        }

    def verify_result(state: MainAgentState) -> dict[str, Any]:
        """Check tool evidence without mutating the underlying result."""
        try:
            verification = verify_turn(
                route=str(state.get("route", "")),
                question=str(
                    state.get(
                        "effective_question",
                        state.get("question", ""),
                    )
                ),
                answer=str(state.get("answer", "")),
                turn_status=str(state.get("status", "success")),
                error=str(state.get("error", "")),
                text2sql_result=state.get("text2sql_result", {}),
                analysis_requests=state.get("analysis_requests", []),
                analysis_results=state.get("analysis_results", []),
            )
        except Exception as error:  # noqa: BLE001 - verification must not crash
            verification = {
                "tool": "result_verifier",
                "status": "needs_review",
                "checks": [],
                "evidence_refs": [],
                "limitations": [
                    "The verifier raised an internal error.",
                ],
                "summary": (
                    "Verification could not complete: "
                    f"{type(error).__name__}: {error}"
                ),
            }
        return {"verification_result": verification}

    def record_turn(state: MainAgentState) -> dict[str, Any]:
        """Append the completed conversation turn to persistent history."""
        history = state.get("history", [])
        return {
            "history": [
                {
                    "turn_id": f"turn-{len(history) + 1}",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "user_id": state.get("user_id", "default"),
                    "question": state.get("question", ""),
                    "request_id": state.get("request_id", ""),
                    "thread_id": state.get("thread_id", ""),
                    "effective_question": state.get("effective_question", ""),
                    "route": state.get("route"),
                    "route_reason": state.get("route_reason"),
                    "status": state.get("status", "success"),
                    "answer": state.get("answer", ""),
                    "error": state.get("error", ""),
                    "verification": {
                        "status": state.get("verification_result", {}).get(
                            "status",
                            "not_applicable",
                        ),
                        "summary": state.get("verification_result", {}).get(
                            "summary",
                            "",
                        ),
                        "checks": state.get("verification_result", {}).get(
                            "checks",
                            [],
                        ),
                        "limitations": state.get(
                            "verification_result",
                            {},
                        ).get("limitations", []),
                    },
                    "analysis_actions": [
                        {
                            "index": index,
                            "action": result.get("action", ""),
                            "status": result.get("status", "success"),
                            "error": result.get("error", ""),
                            "request": (
                                state.get("analysis_requests", [])[index]
                                if index < len(state.get("analysis_requests", []))
                                else {}
                            ),
                        }
                        for index, result in enumerate(
                            state.get("analysis_results", [])
                        )
                    ],
                    "context_compacted": bool(
                        state.get("conversation_context", {}).get("compacted")
                    ),
                    "context_estimated_tokens": state.get(
                        "conversation_context", {}
                    ).get("estimated_tokens", 0),
                }
            ]
        }

    builder = StateGraph(MainAgentState)
    builder.add_node("route_request", route_request)
    builder.add_node("data_analysis", run_data_analysis)
    builder.add_node("text2sql", run_text2sql)
    builder.add_node("unsupported", unsupported)
    builder.add_node("verify_result", verify_result)
    builder.add_node("record_turn", record_turn)
    builder.add_edge(START, "route_request")
    builder.add_conditional_edges(
        "route_request",
        lambda state: state.get("route", "unsupported"),
        {
            "data_analysis": "data_analysis",
            "text2sql": "text2sql",
            "unsupported": "unsupported",
        },
    )
    builder.add_edge("data_analysis", "verify_result")
    builder.add_edge("text2sql", "verify_result")
    builder.add_edge("unsupported", "verify_result")
    builder.add_edge("verify_result", "record_turn")
    builder.add_edge("record_turn", END)
    return builder.compile(
        name="saas_main_agent",
        checkpointer=checkpointer,
    )


def _analysis_permission_error(
    request: dict[str, Any],
    policy: dict[str, Any],
) -> str:
    """Return why one analysis is forbidden, or an empty string when allowed."""
    action = str(request.get("action", ""))
    required_tables = {
        "forecast": {"subscriptions"},
        "anomaly": {"churn_events", "accounts"},
        "anomaly_scan": {"churn_events", "accounts"},
        "attribution": {
            "subscriptions",
            "plans",
            "accounts",
            "sales_reps",
        },
    }.get(action, set())
    allowed_tables = policy.get("allowed_tables")
    if allowed_tables is not None and not required_tables <= set(allowed_tables):
        return "analysis requires tables outside the user's permission"

    allowed_regions = policy.get("allowed_regions")
    allowed_sources = policy.get("allowed_sources")
    source_id = str(request.get("source_id", "saas_sqlite"))
    if allowed_sources is not None and source_id not in allowed_sources:
        return f"data source is not permitted: {source_id}"
    if allowed_regions is None:
        return ""
    if action == "anomaly":
        requested_region = str(request.get("region", DEFAULT_REGION))
        if requested_region not in allowed_regions:
            return f"region is not permitted: {requested_region}"
        return ""
    if action == "anomaly_scan":
        requested_regions = {
            str(region) for region in request.get("regions", [])
        }
        denied = requested_regions - set(allowed_regions)
        if denied:
            return f"regions are not permitted: {sorted(denied)}"
        return ""
    return "this analysis is unavailable under region-level restrictions"


def _aggregate_analysis_status(results: list[dict[str, Any]]) -> str:
    """Combine per-action outcomes into the public turn status."""
    if not results:
        return "error"
    success_count = sum(
        result.get("status", "success") != "error" for result in results
    )
    if success_count == len(results):
        return "success"
    if success_count == 0:
        return "error"
    return "partial_success"


def _format_analysis_results(results: list[dict[str, Any]]) -> str:
    """Render one action directly or combine multiple analysis sections."""
    if not results:
        return "No analysis action was executed."
    if len(results) == 1:
        return format_analysis_result(results[0])
    titles = {
        "forecast": "MRR forecast",
        "anomaly": "Churn anomaly detection",
        "anomaly_scan": "Regional churn anomaly scan",
        "attribution": "MRR change attribution",
    }
    sections = []
    for index, result in enumerate(results, start=1):
        action = str(result.get("action", "analysis"))
        sections.append(
            f"{index}. {titles.get(action, action)}\n"
            f"{format_analysis_result(result)}"
        )
    return "\n\n".join(sections)


def _build_text2sql_factory(fixture_mode: bool) -> Callable[[], Any]:
    """Create a lazy Text2SQL graph factory for the selected mode."""
    from agent.minimal_text2sql import build_graph as build_text2sql_graph

    if fixture_mode:
        from agent.fake_llm import FakeLLM

        return lambda: build_text2sql_graph(
            planner=FakeLLM(),
            audit_path=False,
        )

    def build_with_provider():
        """Create the configured real Text2SQL planner graph."""
        from agent.llm_planner import DeepSeekPlanner
        from agent.resilience import build_resilient_planner

        primary = DeepSeekPlanner()
        fallback = None
        if os.getenv("FALLBACK_DEEPSEEK_API_KEY"):
            fallback = DeepSeekPlanner(
                model=os.getenv(
                    "FALLBACK_DEEPSEEK_MODEL",
                    os.getenv("DEEPSEEK_MODEL", "deepseek-flash"),
                ),
                base_url=os.getenv(
                    "FALLBACK_DEEPSEEK_BASE_URL",
                    os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
                ),
                api_key=os.getenv("FALLBACK_DEEPSEEK_API_KEY"),
            )
        planner = build_resilient_planner(primary, fallback=fallback)
        return build_text2sql_graph(planner=planner)

    return build_with_provider


def main() -> int:
    """Run the main-agent CLI and print its route and answer."""
    parser = argparse.ArgumentParser(description="Run the SaaS main agent.")
    parser.add_argument("question", help="Question to route and answer.")
    parser.add_argument(
        "--fixture",
        action="store_true",
        help="Use Gold fixtures for offline evaluation only.",
    )
    args = parser.parse_args()

    graph = build_agent_graph(
        text2sql_factory=_build_text2sql_factory(args.fixture)
    )
    result = graph.invoke({"question": args.question})
    print(f"route: {result.get('route')}")
    print(f"reason: {result.get('route_reason')}")
    verification = result.get("verification_result", {})
    print(f"verification: {verification.get('status')}")
    print(result.get("answer", ""))
    return 0 if result.get("status") != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
