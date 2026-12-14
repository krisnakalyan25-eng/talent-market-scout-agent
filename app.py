"""TalentScout AI. Provider clients are constructed only for admitted live runs."""
import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

import dashboard as ui
from agent.report import MarketBrief
from agent.web_session import Session, valid_request

ROOT = Path(__file__).resolve().parent
SAMPLES = {"Bangalore · Data Analyst": "clear_request",
           "Austin · Software Engineer": "ambiguous_request"}
PAGES = ("New Analysis", "Sample Reports", "How It Works", "About and Methodology")
EXAMPLES = ("Data Analyst in Bangalore", "Engineer in Texas")


def graph_factory():
    from agent.graph import build_graph
    return build_graph(max_concurrency=2)


def navigate(page):
    st.session_state.page = page


def reset():
    st.session_state.workflow.reset()
    st.session_state.draft = ""
    st.session_state.answers = {}
    st.session_state.stage = 0
    st.session_state.asked = False
    navigate(PAGES[0])


def set_example(request):
    article = "an" if request.startswith("Engineer") else "a"
    st.session_state.request = st.session_state.draft = f"I want to hire {article} {request}."


def save_draft():
    st.session_state.draft = st.session_state.request


def remember_answer(key):
    st.session_state.answers[key] = st.session_state[key]


def load_settings():
    # Streamlit loads root-level secrets into the server environment on first access.
    try:
        st.secrets.get("SCOUT_LIVE_ENABLED")
    except FileNotFoundError:
        pass
    load_dotenv(ROOT / ".env")


def availability(flow):
    reason = flow.blocked()
    if reason:
        st.info(reason)
        st.button("Check availability", key="availability")
    return not reason


def landing(flow):
    ui.hero()
    ui.progress(0, False, "idle")
    with st.container(key="request_panel"):
        st.subheader("Start a new analysis", anchor=False)
        if "request" not in st.session_state:
            st.session_state.request = st.session_state.draft
        text = st.text_area("Hiring request", key="request", max_chars=1200, height=118,
                            on_change=save_draft,
                            placeholder="Describe the role, location and any seniority or work-mode requirements.")
        with st.container(horizontal=True, vertical_alignment="center"):
            st.caption("Try an example")
            for example in EXAMPLES:
                st.button(example, on_click=set_example, args=(example,))
        available = availability(flow)
        if available:
            st.caption("Gemini reads your request first. Job searches wait for your approval.")
        enabled = available and valid_request(text) and not flow.busy
        with st.container(horizontal=True):
            if st.button("Analyze Talent Market", type="primary", disabled=not enabled,
                         key=f"analyze-{flow.revision}"):
                if flow.enqueue(text, flow.revision):
                    st.session_state.draft = text.strip()
                st.rerun()
            st.button("Explore Sample Reports", on_click=navigate, args=(PAGES[1],))
    ui.how_it_works()


def pause(flow):
    data = flow.pending
    rev = flow.revision
    clarify = data["type"] == "clarification"
    with st.container(key="answers" if clarify else "review"):
        st.subheader("Clarify your hiring request" if clarify else "Approve your search plan", anchor=False)
        st.caption("Original request")
        st.text(st.session_state.draft)
        st.divider()
        if clarify:
            answers = []
            for i, question in enumerate(data["questions"], 1):
                key = f"answer-{rev}-{i}"
                if key not in st.session_state:
                    st.session_state[key] = st.session_state.answers.get(key, "")
                st.text(question)
                answers.append(st.text_input(f"Answer {i}", key=key, max_chars=300,
                                             on_change=remember_answer, args=(key,)))
            value = answers
        else:
            plan = data["plan"]
            for col, (name, field) in zip(st.columns(4), [
                    ("Role", "primary_role"), ("Location", "location"),
                    ("Country code", "country"), ("Currency", "currency")]):
                col.caption(name)
                col.text(plan[field])
            for field in ("seniority", "work_mode"):
                if plan.get(field):
                    st.text(f"{field.replace('_', ' ').capitalize()} · {plan[field]}")
            if data["error"]:
                st.warning(data["error"])
            st.caption("These details are fixed. Edit the search settings below or approve them as shown.")
            titles = st.text_area("Title variants · one per line", "\n".join(plan["title_variants"]),
                                  key=f"titles-{flow.thread_id}", max_chars=600)
            edits = {"title_variants": titles.splitlines()}
            for col, (field, label, maximum) in zip(st.columns(3), [
                    ("max_days_old", "Search window (days)", 90),
                    ("target_count", "Target posting count", 300),
                    ("results_per_page", "Results per page", 50)]):
                edits[field] = col.number_input(label, 1, maximum, plan[field],
                                               key=f"{field}-{flow.thread_id}")
            st.caption("The confirmed role stays in the search. If evidence is limited, the window "
                       "can widen up to 90 days. Geography stays fixed.")
            value = ({"action": "edit", "edits": edits} if any(plan[k] != v for k, v in edits.items())
                     else {"action": "approve"})
        available = availability(flow)
        with st.container(horizontal=True):
            send = st.button("Continue" if clarify else "Approve and Analyze",
                             type="primary", disabled=not available, key=f"send-{rev}")
            cancel = st.button("Cancel", key=f"cancel-{rev}")
        if cancel or send:
            flow.enqueue({"action": "cancel"} if cancel else value, rev)
            st.rerun()


def new_analysis(flow):
    state = st.session_state
    if flow.status == "idle":
        landing(flow)
        return
    if flow.queued:
        _, value = flow.queued
        cancelling = value == {"action": "cancel"}
        approving = state.stage == 2 and not cancelling
        indicator = st.empty()

        def show_stage(index):
            state.stage = index
            with indicator:
                ui.progress(index, state.asked, "running")

        show_stage(state.stage)
        message = ("Cancelling…" if cancelling else "Checking the plan, then collecting and analyzing ads…"
                   if approving else "Reviewing hiring details…")
        with st.spinner(message):
            flow.execute(graph_factory, on_collection=lambda: show_stage(3))
        if flow.pending:
            if flow.pending["type"] == "clarification":
                state.stage, state.asked = 1, True
            else:
                state.stage = 2
        elif flow.result:
            state.stage = 4
        st.rerun()
    ui.progress(state.stage, state.asked, flow.status)
    if flow.busy:
        st.warning("The page refreshed during a run. It will not be resubmitted.")
        st.button("Discard interrupted run", on_click=reset)
    elif flow.pending:
        pause(flow)
    elif flow.result:
        ui.render(flow.result, False, reset, "Start New Analysis")
    else:
        if flow.status == "cancelled":
            st.info("Run cancelled. No job search was started.")
        else:
            st.error(flow.error or "This analysis stopped.")
        st.button("Start New Analysis", on_click=reset)


def main():
    st.set_page_config(page_title="TalentScout AI", layout="wide", initial_sidebar_state="auto")
    st.html(ROOT / "dashboard.css")
    state = st.session_state
    if "workflow" not in state:
        state.workflow = Session()
        reset()
    flow = state.workflow
    with st.sidebar:
        ui.brand()
        st.caption("WORKSPACE")
        for page, icon in zip(PAGES, ("add_circle", "assessment", "route", "info")):
            st.button(page, icon=f":material/{icon}:", width="stretch", on_click=navigate,
                      args=(page,), type="primary" if state.page == page else "secondary",
                      disabled=flow.busy)
        st.divider()
        st.caption("Start a live analysis or explore saved reports without using a live run.")
    with st.container(key="workspace"):
        if state.page == PAGES[0]:
            load_settings()
            new_analysis(flow)
        elif state.page == PAGES[1]:
            st.caption("SAMPLE REPORTS · NO LIVE API CALLS")
            selected = st.selectbox("Saved market", list(SAMPLES))
            path = ROOT / "samples" / SAMPLES[selected] / "brief.json"
            active = flow.status in ("waiting", "running")
            ui.render(MarketBrief.model_validate_json(path.read_bytes()), True,
                      (lambda: navigate(PAGES[0])) if active else reset,
                      "Resume Analysis" if active else "Start New Analysis")
        elif state.page == PAGES[2]:
            ui.how_it_works()
            st.info("Only live runs use the providers. Answer any clarification questions and approve "
                    "the search settings before job collection. Cancel at either pause.")
            st.button("New Analysis", key="guide-new", on_click=navigate, args=(PAGES[0],))
        else:
            with st.container(key="method"):
                st.header("About and Methodology", anchor=False)
                st.write("TalentScout AI summarizes advertised demand. Job ads do not measure candidate supply.")
                st.subheader("Collection", anchor=False)
                st.write("Searches use Adzuna, remove duplicates and check occupation and geography. "
                         "Gemini reviews ambiguous matches. Uncertain ads stay out of the analysis.")
                st.subheader("Pay and skills", anchor=False)
                st.write("Pay uses midpoint observations grouped by verified currency and period. "
                         "Predicted salaries are excluded. Five comparable ranges are needed to suggest a band. "
                         "Skill counts represent ads with an observed mention.")
                st.subheader("Confidence", anchor=False)
                st.write("Fewer than 10 supporting ads gives Low confidence, 10–49 Medium and 50+ High. "
                         "Limited coverage or a target shortfall can reduce these ratings. "
                         "The hiring outlook is directional. Check Run Notes for each report’s rules.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        st.error("Unable to load this view. Check the server configuration.")
