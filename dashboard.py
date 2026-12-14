"""Presentation only. HTML is limited to app-authored copy and fixed stage names."""
import streamlit as st

from agent.report import MarketBrief, render_markdown


STAGES = ("Hiring request", "Clarification", "Search plan approval",
          "Collection and analysis", "Market brief")
TABS = ("Overview", "Demand", "Compensation", "Skills", "Recommendations", "Run Notes")


def brand():
    with st.container(key="brand"):
        st.html("""
        <div class="ts-brand">
          <i aria-hidden="true"></i><div>TalentScout <span>AI</span></div>
        </div>""")
        st.caption("AI-Powered Talent Market Intelligence")


def hero():
    st.html("""
    <section class="ts-hero">
      <div class="ts-copy">
        <div class="ts-eyebrow"><span>TalentScout AI &middot; </span>AI-Powered Talent Market Intelligence</div>
        <h1>Who’s hiring for your role?</h1>
        <p>Explore employer demand, advertised pay and the skills employers mention.
        Start with a job title and location, then review the search before it runs.</p>
      </div>
      <i aria-hidden="true"></i>
    </section>""")


def how_it_works():
    with st.container(key="guide"):
        st.subheader("How It Works", anchor=False)
        st.html("""
        <div class="ts-flow">
          <article><span>01</span><b>Describe the hire</b><p>Gemini reads your request and asks about missing details.</p></article>
          <article><span>02</span><b>Review the plan</b><p>Check the role and market. Adjust titles, dates and search limits.</p></article>
          <article><span>03</span><b>Compare job ads</b><p>Adzuna supplies postings. The agent removes duplicates and checks relevance.</p></article>
          <article><span>04</span><b>Use the brief</b><p>Inspect evidence and confidence, then download the findings.</p></article>
        </div>""")
        st.divider()
        st.caption("LangGraph coordinates each step and pauses for your input. Gemini interprets language. "
                   "Python calculates the statistics from Adzuna job ads.")


def stage_labels(index, asked, status):
    labels = []
    for i in range(len(STAGES)):
        if i == 1 and index > 1 and not asked:
            label = "Skipped"
        elif i < index or status == "done":
            label = "Complete"
        elif i > index:
            label = "Pending"
        elif status == "cancelled":
            label = "Cancelled"
        elif status == "failed":
            label = "Stopped"
        else:
            label = "Current"
        labels.append(label)
    return labels


def progress(index, asked, status):
    labels = stage_labels(index, asked, status)
    parts = []
    for i, (name, label) in enumerate(zip(STAGES, labels), 1):
        style = "stopped" if label == "Cancelled" else label.lower()
        parts.append(f'<div class="{style}"><strong>{i}. {name}</strong><small>{label}</small></div>')
    st.html('<section aria-label="Workflow progress" class="ts-steps">' + "".join(parts) + "</section>")


def bars(rows, label, *, horizontal=True):
    """Pass labels as chart data, never as HTML or Vega expressions."""
    if not rows:
        st.caption("No observations available for this chart.")
        return
    data = [{"category": name, "count": count} for name, count in rows]
    category = {"field": "category", "type": "nominal", "sort": [n for n, _ in rows],
                "axis": {"title": None, "labelAngle": 0, "labelLimit": 150, "ticks": False}}
    count = {"field": "count", "type": "quantitative", "title": "Postings",
             "axis": {"tickMinStep": 1}, "scale": {"zero": True}}
    xy = {"x": count, "y": category} if horizontal else {"x": category, "y": count}
    st.vega_lite_chart(data=data, spec={
        "mark": {"type": "bar", "cornerRadiusEnd": 4, "color": "#3268db", "size": 18 if horizontal else 32},
        "encoding": {**xy, "tooltip": [
            {"field": "category", "type": "nominal", "title": label},
            {"field": "count", "type": "quantitative", "title": "Postings"}]}
    }, width="stretch", height=max(180, len(data)*32) if horizontal else 235, alt=label)


def demand_panel(brief):
    d, n = brief.demand, brief.run_notes
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("Top employers", anchor=False)
        bars([(row["name"], row["posting_count"]) for row in d["top_employers"]], "Employer")
    with right:
        st.subheader("Posting recency", anchor=False)
        recency = d["posting_recency"]
        st.caption("Cumulative days before the run. Each longer window includes the shorter ones.")
        bars([(f"≤ {days}d", recency[f"last_{days}_days"]) for days in (7, 30, 60, 90)]
             if recency["valid_date_count"] else [], "Cumulative window", horizontal=False)
        st.caption(f"{recency['valid_date_count']} ads with valid dates")
    st.markdown("**Collection target**")
    st.progress(min(1.0, n.counts["relevant"] / n.target),
                text=f"{n.counts['relevant']} of {n.target} relevant postings · {n.shortfall} short")
    st.dataframe([n.counts], hide_index=True, width="stretch")


def compensation_panel(pay):
    st.subheader("Advertised pay", anchor=False)
    total = pay["total_relevant_postings"]
    if total:
        st.progress(pay["disclosed_count"] / total,
                    text=f"{pay['disclosed_count']} of {total} disclosed pay ({pay['disclosure_percentage']}%)")
    else:
        st.info("No relevant postings to assess for pay disclosure.")
    st.caption(f"{pay['usable_observations']} comparable observations · {pay['currency']}")
    if not pay["by_period"]:
        st.info("Median and middle 50% unavailable. No comparable ranges with a verified period and currency.")
    for period, stats in pay["by_period"].items():
        band = stats["middle_50_band"]
        st.text(f"{period.capitalize()} · {stats['observations']} observations")
        a, b = st.columns(2)
        a.metric("Median", f"{pay['currency']} {stats['median']:,.2f}", border=True)
        b.metric("Middle 50%", f"{pay['currency']} {band[0]:,.2f} – {band[1]:,.2f}" if band else "Unavailable", border=True)
    if pay["exclusions"]:
        st.markdown("**Excluded observations**")
        st.dataframe([{"Reason": k.replace("_", " ").capitalize(), "Postings": v}
                      for k, v in pay["exclusions"].items()], hide_index=True, width="stretch")


def notes_panel(brief):
    n = brief.run_notes
    st.caption(f"{n.source} · {n.timestamp_utc.isoformat()} · {n.synthesis}")
    st.text(n.original_request)
    with st.expander("Clarification and approval"):
        if not n.clarification_history:
            st.caption("No clarification recorded.")
        for turn in n.clarification_history:
            for q, a in zip(turn["questions"], turn["answers"]):
                st.text(q)
                st.text(a)
        st.text("Approval: " + (n.approval_status or "Not recorded in this historical sample"))
        st.json({"confirmed": n.confirmed_details, "proposal": n.proposed_plan,
                 "edits": n.plan_edits, "search_plan": n.approved_plan or n.search_plan})
    with st.expander("Collection, retries and broadening"):
        st.text(brief.stop_reason)
        st.dataframe([n.counts], hide_index=True, width="stretch")
        st.caption(f"{n.broadening_attempts} expansions · {n.initial_days} to {n.effective_days} days")
        if n.broadening_history:
            st.dataframe(n.broadening_history, hide_index=True, width="stretch")
        st.json({"search_errors": n.search_errors, "model_failures_and_retries": n.llm_failures,
                 "skills_coverage": n.skills_coverage})
    with st.expander("Assumptions, limitations and methodology"):
        for label, items in (("Assumptions", n.assumptions), ("Limitations", n.limitations),
                             ("Methodology", n.methodology)):
            st.markdown(f"**{label}**")
            for line in items:
                st.text("• " + line)


def render(brief: MarketBrief, saved, restart, restart_label):
    d, pay, outlook = brief.demand, brief.compensation, brief.hiring_outlook
    label = "Saved sample" if saved else "Live analysis"
    st.badge(f"{label} · {d['search_window_days']}-day window", color="blue")
    with st.container(key="role"):
        st.text(brief.role)
    st.text(brief.location)
    with st.container(horizontal=True, gap="small"):
        st.download_button("Download JSON", brief.model_dump_json(indent=2, exclude_unset=True),
                           "brief.json", "application/json", on_click="ignore")
        st.download_button("Download Markdown", render_markdown(brief), "brief.md",
                           "text/markdown", on_click="ignore")
        st.button(restart_label, type="primary", on_click=restart, key="restart")
    with st.container(key="kpis"):
        for col, (name, value) in zip(st.columns(4), [
                ("Relevant postings", d["total_relevant_postings"]),
                ("Unique employers", d["unique_employers"]),
                ("Salary disclosure", f"{pay['disclosure_percentage']}%" if pay["total_relevant_postings"] else "Unavailable"),
                ("Hiring outlook", outlook.rating)]):
            col.metric(name, value, border=True)
    insights = {i.category: i for i in brief.insights}
    with st.container(key="report"):
        overview, demand, compensation, skills, recommendations, notes = st.tabs(TABS)
        with overview:
            st.text(brief.summary)
            for col, item in zip(st.columns(3), brief.insights):
                with col:
                    st.markdown(f"**{item.category}**")
                    st.badge(f"{item.confidence} confidence", color="blue" if item.confidence != "Low" else "orange")
                    st.text(item.finding)
                    st.caption(f"{item.supporting_postings} supporting postings")
                    st.text(item.limitation)
        with demand:
            demand_panel(brief)
        with compensation:
            compensation_panel(pay)
        with skills:
            st.subheader("Most mentioned skills", anchor=False)
            st.caption(f"{insights['Skills'].confidence} confidence across {brief.postings_analyzed_for_skills} "
                       "analyzed ads. Each skill counts once per posting.")
            coverage = brief.run_notes.skills_coverage
            if "with_skills" in coverage:
                st.caption(f"Processed {coverage['coverage_pct']}% of relevant ads. "
                           f"{coverage['with_skills']} ads ({coverage['skill_coverage_pct']}%) "
                           "contained at least one validated skill.")
            top = sorted(brief.skills.items(), key=lambda item: -item[1])[:10]
            chart, table = st.columns([3, 2])
            with chart:
                bars(top, "Skill")
            if top:
                table.dataframe([{"Skill": name, "Ads": count} for name, count in top],
                                hide_index=True, width="stretch")
        with recommendations:
            rec = brief.recommendations
            st.markdown("**Suggested title**")
            st.text(rec.suggested_title)
            st.markdown("**Lead skills**")
            st.text(", ".join(rec.lead_skills) or "Unavailable")
            st.markdown("**Suggested salary**")
            st.text(rec.salary_status)
            if rec.salary_band:
                st.text(f"{rec.currency} {rec.salary_band[0]:,.2f} – {rec.salary_band[1]:,.2f} ({rec.period})")
            st.text(rec.reasoning)
            st.divider()
            st.markdown(f"**{outlook.rating}** · {outlook.confidence} confidence")
            st.text(outlook.reason)
        with notes:
            notes_panel(brief)
