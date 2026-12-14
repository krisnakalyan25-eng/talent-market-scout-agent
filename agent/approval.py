"""Shared approval policy for the CLI and browser."""
from langgraph.types import interrupt
from pydantic import ValidationError

from agent.schemas import SearchPlan
from agent.state import AgentState

EDITABLE = {"title_variants", "max_days_old", "target_count", "results_per_page"}
MAX_SUBMISSIONS = 3


def validate_edits(proposal, changes):
    if not isinstance(changes, dict) or changes.keys() - EDITABLE:
        raise ValueError("Only titles, days, target and page size can change.")
    plan = SearchPlan.model_validate({**proposal, **changes}, strict=True).model_dump()
    if "title_variants" in changes:
        titles = [plan["primary_role"]]
        seen = {titles[0].casefold()}
        for value in plan["title_variants"]:
            title = value.strip()
            if not title or len(title) > 120 or not title.isprintable():
                raise ValueError("Use nonempty titles up to 120 characters.")
            if title.casefold() not in seen:
                seen.add(title.casefold())
                titles.append(title)
        if len(titles) > 5:
            raise ValueError("Include at most four alternatives to the confirmed role.")
        plan["title_variants"] = titles
    edits = {k: plan[k] for k in sorted(EDITABLE) if plan[k] != proposal[k]}
    if edits:
        plan["assumptions"] = ["Approved settings supersede proposed defaults.",
                               f"Initial window {plan['max_days_old']} days, target "
                               f"{plan['target_count']}, page size {plan['results_per_page']}."]
    return plan, edits


def approve_plan_node(state: AgentState):
    proposed = state["proposed_plan"]
    automatic = state.get("auto_approve") is True
    error = ""
    # interrupt replays earlier resume values in order. No external effects here.
    for attempt in range(1, MAX_SUBMISSIONS + 1):
        answer = {"action": "approve"} if automatic else interrupt({
            "type": "plan_approval", "plan": proposed, "error": error,
            "attempt": attempt, "limit": MAX_SUBMISSIONS,
        })
        if isinstance(answer, dict) and answer.get("action") == "cancel":
            return {"approval_status": "cancelled", "status": "cancelled", "plan_edits": {}}
        try:
            if not isinstance(answer, dict) or answer.keys() - {"action", "edits"}:
                raise ValueError("Choose approve, edit or cancel.")
            if answer.get("action") not in ("approve", "edit"):
                raise ValueError("Choose approve, edit or cancel.")
            if answer["action"] == "edit" and not answer.get("edits"):
                raise ValueError("Supply edits or choose approve.")
            if answer["action"] == "approve" and "edits" in answer:
                raise ValueError("Choose edit to change the plan.")
            plan, edits = validate_edits(proposed, answer.get("edits", {}))
        except ValidationError:
            error = "Use 1–5 titles, 1–90 days, target 1–300 and page size 1–50. Numbers must be integers."
            continue
        except ValueError as exc:
            error = str(exc)
            continue
        return {"search_plan": plan, "approved_plan": plan, "plan_edits": edits,
                "approval_status": "auto_approved" if automatic else "edited" if edits else "approved",
                "status": "plan_approved", "assumptions": plan["assumptions"]}
    return {"approval_status": "invalid", "status": "approval_failed", "plan_edits": {},
            "search_errors": ["Plan approval stopped after three invalid responses. " + error]}
