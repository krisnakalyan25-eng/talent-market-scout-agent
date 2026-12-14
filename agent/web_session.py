"""Session-local transitions. No Streamlit dependency, shared graph or disk writes."""
from dataclasses import dataclass, field
import os
from datetime import datetime, timezone
from threading import RLock
from uuid import uuid4
from urllib.parse import urlsplit

from langgraph.types import Command

from agent.report import MarketBrief

LIMIT_MESSAGE = "The live analysis limit has been reached. You can still explore our sample reports."
UNAVAILABLE = "Live analysis is temporarily unavailable. You can still explore our sample reports."


def valid_request(value):
    return isinstance(value, str) and len(value) <= 1200 and any(c.isalpha() for c in value)


def limit(name, maximum):
    try:
        return max(0, min(maximum, int(os.getenv(name, str(maximum)))))
    except ValueError:
        return 0


def utc_day():
    return datetime.now(timezone.utc).date()


class Usage:
    """One process-wide counter, shared by Streamlit sessions. Stores no user data."""

    def __init__(self):
        self.lock = RLock()
        self.day = utc_day()
        self.starts = 0
        self.active = 0

    def blocked(self, runs, *, starting):
        with self.lock:
            if os.getenv("SCOUT_LIVE_ENABLED", "true").strip().lower() not in ("true", "1", "yes"):
                return UNAVAILABLE
            if not all(os.getenv(name, "").strip() for name in (
                    "GOOGLE_API_KEY", "GEMINI_MODEL", "ADZUNA_APP_ID", "ADZUNA_APP_KEY")):
                return UNAVAILABLE
            today = utc_day()
            if today > self.day:
                self.day, self.starts = today, 0
            if self.active >= limit("SCOUT_MAX_CONCURRENT", 2):
                return LIMIT_MESSAGE
            if starting and (runs >= limit("SCOUT_MAX_SESSION_RUNS", 2)
                             or self.starts >= limit("SCOUT_MAX_DAILY_RUNS", 10)):
                return LIMIT_MESSAGE
            return ""


# Imported modules survive Streamlit script reruns and fresh browser sessions.
USAGE = Usage()


@dataclass
class Session:
    graph: object = None
    thread_id: str = ""
    status: str = "idle"
    pending: dict | None = None
    result: MarketBrief | None = None
    runs: int = 0
    revision: int = 0
    busy: bool = False
    error: str = ""
    queued: tuple | None = field(default=None, repr=False)

    def reset(self):
        self.graph = self.pending = self.result = self.queued = None
        self.thread_id = self.error = ""
        self.status = "idle"
        self.revision += 1
        self.busy = False

    def blocked(self):
        return USAGE.blocked(self.runs, starting=self.status == "idle")

    def enqueue(self, value, revision):
        with USAGE.lock:
            if self.busy or revision != self.revision or self.status not in ("idle", "waiting"):
                return False
            starting = self.status == "idle"
            if starting and not valid_request(value):
                return False
            if (starting or value != {"action": "cancel"}) and self.blocked():
                return False
            self.queued = (self.status, value)
            self.busy = True
            self.status = "running"
            self.revision += 1
            return True

    def execute(self, factory, on_collection=None):
        # A queued rerun may never arrive. Reserve only at execution, under the same
        # lock used to consume the action. Never hold this lock across a graph call.
        with USAGE.lock:
            if not self.queued:
                return
            previous, value = self.queued
            self.queued = None
            starting = previous == "idle"
            live = starting or value != {"action": "cancel"}
            if live:
                if USAGE.blocked(self.runs, starting=starting):
                    self.status = previous
                    self.busy = False
                    return
                if starting:
                    self.thread_id = str(uuid4())
                    self.runs += 1
                    USAGE.starts += 1
                USAGE.active += 1
            self.pending = None
        try:
            if previous == "idle":
                self.graph = factory()
                command = {"user_request": value.strip()}
            else:
                command = Command(resume=value)
            config = {"configurable": {"thread_id": self.thread_id}}
            if on_collection and previous == "waiting" and isinstance(value, dict) and value.get("action") in ("approve", "edit"):
                # Observe the actual approval update. Never invoke again to fetch a result.
                for event in self.graph.stream(command, config, stream_mode="updates"):
                    if event.get("approve_plan", {}).get("status") == "plan_approved":
                        on_collection()
                snapshot = self.graph.get_state(config)
                result = {**snapshot.values, "__interrupt__": snapshot.interrupts}
            else:
                result = self.graph.invoke(command, config)
            if result.get("__interrupt__"):
                self.pending = result["__interrupt__"][0].value
                self.status = "waiting"
            elif result.get("market_brief"):
                self.result = MarketBrief.model_validate(result["market_brief"])
                # Adzuna referral query strings can include the application ID.
                self.result.sources = [urlsplit(url)._replace(query="", fragment="").geturl()
                                       for url in self.result.sources]
                self.status = "done"
            elif result.get("status") == "cancelled":
                self.status = "cancelled"
            else:
                self.status = "failed"
                self.error = {
                    "approval_failed": "Three invalid plan responses. Start a new run.",
                    "insufficient_information": "The role or location is still unclear.",
                    "collection_failed": "No search request succeeded. Check provider access and quota.",
                    "intake_failed": "The model could not read the request. Check model access.",
                    "clarification_failed": "The model could not resolve the answers.",
                    "search_planning_failed": "No valid search plan was returned.",
                    "tool_selection_failed": "No valid search tool call was returned."
                }.get(result.get("status"), "The workflow stopped without a brief.")
        except Exception:
            self.status = "failed"
            self.error = "The run stopped. Ask the operator to check configuration and quota."
        finally:
            with USAGE.lock:
                if live:
                    USAGE.active -= 1
                self.busy = False
                if self.status != "waiting":
                    self.graph = None
