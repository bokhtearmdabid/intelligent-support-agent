import json
import logging
import operator
import uuid
from dataclasses import asdict
from typing import Annotated, Literal

from django.conf import settings
from langchain_core.messages import (
    AIMessage, AnyMessage, HumanMessage, SystemMessage, ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from knowledge.retrieval import RetrievedChunk

from .checkpointing import get_checkpointer
from .llm import (
    MAX_TOOL_ROUNDS, TRACE_ARGS_CHARS, LLMResult, LLMUnavailable,
    execute_tool_calls, extract_text, get_chat_model,
)
from .models import RefundRequest
from .prompts import (
    PROMPT_VERSION, SYSTEM_PROMPT, UNDERSTAND_SYSTEM,
    render_router_input, render_user_turn,
)
from .rag import RagContext, retrieve_for_query, sources_for_api
from .refunds import open_refund_request
from .tools import SENSITIVE_TOOL_NAMES, build_action_tools, build_tools

logger = logging.getLogger(__name__)

RECURSION_LIMIT = 30
MAX_STANDALONE_CHARS = 500
RETRIEVAL_INTENTS = {"policy", "both"}

PENDING_NOTICE = (
    "আপনার অনুরোধটি আমাদের সাপোর্ট টিমের কাছে পর্যালোচনার জন্য পাঠানো হয়েছে। "
    "সিদ্ধান্ত হলে এই চ্যাটেই জানানো হবে। / "
    "Your request has been sent to our support team for review. "
    "We will post the decision in this chat."
)


class NotResumable(Exception):
    """থামানো কোনো run পাওয়া যায়নি (checkpoint নেই বা আগেই শেষ)।"""


class Understanding(BaseModel):
    intent: Literal["policy", "order", "both", "smalltalk"] = Field(
        description="Which kind of help the newest message needs."
    )
    standalone_question: str = Field(
        description="The newest message rewritten so it is understandable without the conversation."
    )


class AgentState(TypedDict, total=False):
    question: str
    history: list
    intent: str
    standalone_question: str
    rag_status: str
    chunks: list
    messages: Annotated[list[AnyMessage], add_messages]
    tool_rounds: int
    needs_approval: bool
    requests_made: Annotated[int, operator.add]
    trace: Annotated[list, operator.add]
    input_tokens: Annotated[int, operator.add]
    output_tokens: Annotated[int, operator.add]
    saw_usage: Annotated[bool, operator.or_]
    answer: str


def initial_state(history, message):
    return {
        "question": message,
        "history": [list(item) for item in history],
        "tool_rounds": 0,
        "requests_made": 0,
        "trace": [],
        "input_tokens": 0,
        "output_tokens": 0,
        "saw_usage": False,
    }


def _json(data):
    return json.dumps(data, ensure_ascii=False, default=str)


def _usage(message):
    usage = getattr(message, "usage_metadata", None) or {}
    return {
        "input_tokens": usage.get("input_tokens") or 0,
        "output_tokens": usage.get("output_tokens") or 0,
        "saw_usage": bool(usage),
    }


def context_from_state(state):
    status = state.get("rag_status") or "not_needed"
    chunks = tuple(RetrievedChunk(**c) for c in state.get("chunks") or [])
    return RagContext(status, chunks)


def merge_consecutive(history):
    """পরপর একই role-এর বার্তা জুড়ে দেয় (যেমন: pending-বার্তা + সিদ্ধান্ত-বার্তা)।"""
    merged = []
    for role, content in history:
        if merged and merged[-1][0] == role:
            merged[-1] = (role, merged[-1][1] + "\n\n" + content)
        else:
            merged.append((role, content))
    return merged


def _last_ai_with_calls(messages):
    for message in reversed(messages):
        if isinstance(message, AIMessage) and getattr(message, "tool_calls", None):
            return message
    return None


def build_graph(user, checkpointer=None):
    """এই user-এর জন্য বাঁধা গ্রাফ। প্রতি request-এ (এবং প্রতি resume-এ) নতুন করে।

    user State-এ থাকে না: resume-এ পরিচয় সবসময় DB থেকে আনা তাজা user।
    """
    base_model = get_chat_model()
    read_tools = build_tools(user)
    bindable = read_tools + build_action_tools()
    tools_by_name = {t.name: t for t in read_tools}      # সাধারণ node শুধু পড়ার tool চালায়

    # ---------- nodes ----------
    def understand(state):
        question = state["question"]
        fallback = {
            "intent": "both",
            "standalone_question": question[:MAX_STANDALONE_CHARS],
        }
        try:
            router = base_model.with_structured_output(Understanding, include_raw=True)
            out = router.invoke([
                SystemMessage(content=UNDERSTAND_SYSTEM),
                HumanMessage(content=render_router_input(state.get("history") or [], question)),
            ])
        except LLMUnavailable:
            raise                                   # circuit খোলা: দ্রুত ব্যর্থ
        except Exception:
            logger.warning("Router failed; falling back to intent=both", exc_info=True)
            return fallback

        out = out if isinstance(out, dict) else {}
        usage = _usage(out.get("raw"))
        parsed = out.get("parsed")
        if not isinstance(parsed, Understanding):
            logger.warning("Router returned no valid result (%s); falling back to intent=both",
                           out.get("parsing_error"))
            return {**fallback, **usage}

        standalone = parsed.standalone_question.strip()[:MAX_STANDALONE_CHARS]
        return {
            "intent": parsed.intent,
            "standalone_question": standalone or fallback["standalone_question"],
            **usage,
        }

    def retrieve(state):
        context = retrieve_for_query(state["standalone_question"])
        return {
            "rag_status": context.status,
            "chunks": [asdict(c) for c in context.chunks],
        }

    def prepare(state):
        messages = [SystemMessage(content=SYSTEM_PROMPT)]
        for role, content in merge_consecutive(state.get("history") or []):
            messages.append(
                HumanMessage(content=content) if role == "user" else AIMessage(content=content)
            )
        messages.append(HumanMessage(
            content=render_user_turn(state["question"], context_from_state(state))
        ))
        return {"messages": messages}

    def agent(state):
        model = base_model
        if state.get("intent") != "smalltalk":
            model = base_model.bind_tools(bindable)
        try:
            response = model.invoke(state["messages"])
        except Exception as exc:
            logger.exception("LLM call failed")
            raise LLMUnavailable from exc
        return {"messages": [response], **_usage(response)}

    def tools_node(state):
        calls = list(state["messages"][-1].tool_calls)
        normal = [c for c in calls if c.get("name") not in SENSITIVE_TOOL_NAMES]
        tool_messages, trace = execute_tool_calls(tools_by_name, normal)
        return {
            "messages": tool_messages,
            "trace": trace,
            "tool_rounds": state.get("tool_rounds", 0) + 1,
            "needs_approval": len(normal) != len(calls),
        }

    def approval(state, config: RunnableConfig):
        """সংবেদনশীল call: অনুরোধ তৈরি → থামো → মানুষের সিদ্ধান্ত → ফলাফল।

        ★ resume হলে এই node শুরু থেকে আবার চলে, তাই interrupt()-এর আগের সব ধাপ idempotent।
        """
        thread_id = config["configurable"]["thread_id"]
        ai_message = _last_ai_with_calls(state["messages"])
        calls = [c for c in ai_message.tool_calls if c.get("name") in SENSITIVE_TOOL_NAMES]
        main, extras = calls[0], calls[1:]
        messages, trace = [], []

        def answer(call, payload, ok):
            messages.append(ToolMessage(
                content=_json(payload),
                tool_call_id=call.get("id") or "",
                name=call.get("name") or "",
            ))
            trace.append({
                "tool": str(call.get("name")),
                "args": _json(call.get("args") or {})[:TRACE_ARGS_CHARS],
                "ok": ok,
            })

        too_many = {"error": "one_request_per_turn",
                    "message": "Only one request can be submitted per conversation turn."}
        for call in extras:
            answer(call, too_many, False)

        if state.get("requests_made", 0) >= 1:
            answer(main, too_many, False)
            return {"messages": messages, "trace": trace, "needs_approval": False}

        outcome = open_refund_request(user, thread_id, main.get("args") or {})
        if outcome.error:
            answer(main, {"error": outcome.error, "message": outcome.message}, False)
            return {"messages": messages, "trace": trace, "needs_approval": False}

        interrupt({"type": "refund_approval", "request_id": str(outcome.request.public_id)})

        # ---- এখানে শুধু resume-এর পরে পৌঁছায় ----
        # resume-এর মান শুধু ইঙ্গিত। সত্য সবসময় DB থেকে পড়া
        decided = RefundRequest.objects.get(pk=outcome.request.pk)
        answer(main, {
            "request_id": str(decided.public_id),
            "decision": decided.status,
            "amount": str(decided.amount),
            "staff_note": decided.decision_note,
        }, True)
        return {"messages": messages, "trace": trace,
                "needs_approval": False, "requests_made": 1}

    def finish(state):
        text = extract_text(state["messages"][-1].content)
        if not text:
            logger.error("LLM returned an empty response")
            raise LLMUnavailable("empty response")
        return {"answer": text}

    def give_up(state):
        logger.error("Tool loop did not finish after %s rounds", MAX_TOOL_ROUNDS)
        raise LLMUnavailable("tool loop limit reached")

    # ---------- routing ----------
    def after_understand(state):
        return "retrieve" if state["intent"] in RETRIEVAL_INTENTS else "prepare"

    def after_agent(state):
        if getattr(state["messages"][-1], "tool_calls", None):
            if state.get("tool_rounds", 0) >= MAX_TOOL_ROUNDS:
                return "give_up"
            return "tools"
        return "finish"

    def after_tools(state):
        return "approval" if state.get("needs_approval") else "agent"

    # ---------- wiring ----------
    g = StateGraph(AgentState)
    g.add_node("understand", understand)
    g.add_node("retrieve", retrieve)
    g.add_node("prepare", prepare)
    g.add_node("agent", agent)
    g.add_node("tools", tools_node)
    g.add_node("approval", approval)
    g.add_node("finish", finish)
    g.add_node("give_up", give_up)

    g.add_edge(START, "understand")
    g.add_conditional_edges("understand", after_understand,
                            {"retrieve": "retrieve", "prepare": "prepare"})
    g.add_edge("retrieve", "prepare")
    g.add_edge("prepare", "agent")
    g.add_conditional_edges("agent", after_agent,
                            {"tools": "tools", "finish": "finish", "give_up": "give_up"})
    g.add_conditional_edges("tools", after_tools,
                            {"approval": "approval", "agent": "agent"})
    g.add_edge("approval", "agent")
    g.add_edge("finish", END)
    g.add_edge("give_up", END)
    return g.compile(checkpointer=checkpointer)


# ---------- চালানোর সহায়ক ----------
def _config(thread_id):
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": RECURSION_LIMIT}


def _invoke(graph, graph_input, config):
    try:
        return graph.invoke(graph_input, config=config)
    except GraphRecursionError as exc:
        logger.error("Graph exceeded the recursion limit")
        raise LLMUnavailable("graph recursion limit") from exc


def _discard_thread(checkpointer, thread_id):
    try:
        checkpointer.delete_thread(thread_id)
    except Exception:
        logger.warning("Could not delete checkpoint thread %s", thread_id, exc_info=True)


def _result(final, *, text, pending_request="", offset=(0, 0), extra_trace=()):
    context = context_from_state(final)
    saw = final.get("saw_usage")
    return LLMResult(
        text=text,
        model_name=settings.LLM_MODEL,
        prompt_version=PROMPT_VERSION,
        input_tokens=(final.get("input_tokens") or 0) - offset[0] if saw else None,
        output_tokens=(final.get("output_tokens") or 0) - offset[1] if saw else None,
        tool_trace=tuple(final.get("trace") or ()) + tuple(extra_trace),
        sources=tuple(sources_for_api(context)),
        retrieval_status=context.status,
        intent=final.get("intent", ""),
        pending_request=pending_request,
    )


def run_agent(user, history, message, *, checkpointer=None) -> LLMResult:
    if checkpointer is None:
        checkpointer = get_checkpointer()
    graph = build_graph(user, checkpointer)
    thread_id = uuid.uuid4().hex                 # প্রতি turn-এ নতুন: স্মৃতি DB-র history থেকে আসে
    config = _config(thread_id)

    try:
        final = _invoke(graph, initial_state(history, message), config)
    except Exception:
        _discard_thread(checkpointer, thread_id)
        raise

    interrupts = final.get("__interrupt__")
    if interrupts:                               # মানুষের সিদ্ধান্তের অপেক্ষা: thread রেখে দাও
        request_id = interrupts[0].value["request_id"]
        pending = {"tool": "request_refund", "args": "(sent for staff review)",
                   "ok": True, "pending": True}
        return _result(final, text=PENDING_NOTICE, pending_request=request_id,
                       extra_trace=(pending,))

    _discard_thread(checkpointer, thread_id)
    return _result(final, text=final["answer"])


def resume_agent(user, thread_id) -> LLMResult:
    """থামানো run চালু করে। user অবশ্যই DB-তে রাখা অনুরোধের customer।"""
    checkpointer = get_checkpointer()
    graph = build_graph(user, checkpointer)
    config = _config(thread_id)

    snapshot = graph.get_state(config)
    if not snapshot.next:
        raise NotResumable("no paused run for this thread")
    # pause পর্যন্ত যা খরচ হয়েছে তা আগের বার্তায় গোনা: এখানে শুধু resume-এর পরের অংশ
    before = (snapshot.values.get("input_tokens", 0), snapshot.values.get("output_tokens", 0))

    final = _invoke(graph, Command(resume="decided"), config)
    if final.get("__interrupt__"):
        raise NotResumable("graph paused again")
    _discard_thread(checkpointer, thread_id)
    return _result(final, text=final["answer"], offset=before)