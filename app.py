"""
app.py
Frontend of the time tracker, built with Streamlit.
Start with:  streamlit run app.py
The browser opens automatically (http://localhost:8501).

Note: Streamlit runs this whole file again after EVERY click.
That's why all data lives in the database, not in normal variables.
"""

import io
from datetime import date, datetime

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from matplotlib.patches import Patch

import tracker
from calculations import BUDGET_WARNING_LEVEL, VAT_RATE, parse_datetime

# -----------------------------
# Constants
# -----------------------------
WARNING_PERCENT = round(BUDGET_WARNING_LEVEL * 100)  # 80 -> used in texts and charts
VAT_PERCENT = round(VAT_RATE * 100)                  # 20
BUDGET_COLOR = "#DDDDDD"
STATUS_COLORS = {"ok": "#55A868", "warning": "#DD8452", "exceeded": "#C44E52"}

# -----------------------------
# Setup
# -----------------------------
st.set_page_config(page_title="Time Tracker", page_icon="⏱️", layout="wide")

# One style for all charts (same size, no top/right frame, light grid)
plt.rcParams.update({
    "figure.figsize": (6, 4),
    "font.size": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "axes.axisbelow": True,
    "axes.titleweight": "bold",
    "figure.constrained_layout.use": True,  # titles, labels and legends fit into the figure
})


def show_chart(fig):
    """
    Show a chart always in exactly the same size (6 x 4 inch).
    st.pyplot cuts away the empty border of each chart, so charts with long labels
    or a pie chart would be shown bigger or smaller than the others.
    """
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=200)
    plt.close(fig)
    st.image(buffer, width="stretch")


def keep_bars_narrow(ax, count, min_slots, axis="x", reverse=False):
    """
    Reserve room for at least min_slots bars, so every bar has the same width
    and a single bar (or a few bars) stays narrow and centered.
    axis="x" for vertical bars, axis="y" for horizontal bars.
    reverse=True shows the first bar on top.
    """
    padding = (max(count, min_slots) - count) / 2
    low, high = -0.5 - padding, count - 0.5 + padding
    limits = (high, low) if reverse else (low, high)
    if axis == "x":
        ax.set_xlim(*limits)
    else:
        ax.set_ylim(*limits)


def none_if_all(choice):
    """Filters: 'All' means no filter -> None."""
    return None if choice == "All" else choice


tracker.prepare_database()  # first start: tables and example data

persons = tracker.get_persons()
projects = tracker.get_projects()
project_ids = [p["project_id"] for p in projects]
project_labels = {p["project_id"]: f'{p["project_id"]} – {p["name"]}' for p in projects}

st.sidebar.title("Time Tracker")
st.sidebar.caption("Project Time Tracking & Invoicing")
page_icons = {"Time tracking": "⏱️ Time Tracking", "Entries": "📋 Entries",
              "Invoice": "🧾 Invoice", "Dashboard": "📊 Dashboard"}
page = st.sidebar.radio("Navigation", list(page_icons), format_func=lambda p: page_icons[p])


# -----------------------------
# Page 1: Time tracking
# -----------------------------
if page == "Time tracking":
    st.title("Time Tracking")

    person_id = st.text_input("Personal ID", placeholder="e.g. E001")
    person = tracker.get_person(person_id) if person_id else None

    if person_id and person is None:
        st.error("Unknown personal ID.")

    if person:
        st.success(f'Hello {person["name"]} ({person["role_name"]}).')

        running = tracker.get_running_timer(person_id)

        # --- Timer ---
        st.subheader("Timer")
        # Show the message from the last stop (survives st.rerun())
        if "last_saved" in st.session_state:
            st.success(st.session_state.pop("last_saved"))

        if running:
            started = parse_datetime(running["start_time"])

            # Only this part is redrawn every second, so the seconds keep ticking.
            # Display only: start and end time are saved exactly as before.
            @st.fragment(run_every=1)
            def show_elapsed():
                seconds = int((datetime.now() - started).total_seconds())
                elapsed = f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"
                st.metric("⏱️ Running for", elapsed, border=True)

            col1, col2 = st.columns([1, 2])
            with col1:
                show_elapsed()
            col2.info(f'Started at {running["start_time"][11:16]}  \n'
                      f'{project_labels[running["project_id"]]}: {running["description"]}')
            if st.button("⏹️ Stop timer", type="primary"):
                hours = tracker.stop_timer(person_id)
                minutes = round(hours * 60)
                st.session_state["last_saved"] = f"Saved: {hours} hours ({minutes} min)."
                st.rerun()
        else:
            project_id = st.selectbox("Project", project_ids,
                                      format_func=lambda pid: project_labels[pid])
            description = st.text_input("Activity description")
            billable = st.checkbox("Billable", value=True)
            if st.button("▶️ Start timer", type="primary"):
                try:
                    tracker.start_timer(person_id, project_id, description, billable)
                    st.rerun()
                except ValueError as error:
                    st.error(error)

        # --- Manual entry ---
        st.subheader("Manual Entry")
        with st.form("manual_entry", clear_on_submit=True):
            m_project = st.selectbox("Project", project_ids,
                                     format_func=lambda pid: project_labels[pid])
            m_description = st.text_input("Activity description")
            m_date = st.date_input("Date", value=date.today())
            m_hours = st.number_input("Hours", min_value=0.0, step=0.25)
            m_billable = st.checkbox("Billable", value=True)
            if st.form_submit_button("Save entry"):
                try:
                    tracker.add_manual_entry(person_id, m_project, m_description,
                                             m_date, m_hours, m_billable)
                    st.success("Entry saved.")
                except ValueError as error:
                    st.error(error)


# -----------------------------
# Page 2: Entries
# -----------------------------
elif page == "Entries":

    def reset_selection():
        """
        Clear the selected row after an edit or delete. The table remembers the
        row number, not the entry -> otherwise the next entry would be selected.
        A new key creates a new table without a selection.
        """
        st.session_state["table_version"] = st.session_state.get("table_version", 0) + 1

    @st.dialog("Edit Entry")
    def edit_dialog(entry):
        """Pop-up window to change one entry (opened with the Edit button)."""
        entry_id = int(entry["entry_id"])
        st.caption(f'Entry #{entry_id} – {entry["person_name"]} – {entry["start_time"]}')
        e_project = st.selectbox("Project", project_ids,
                                 index=project_ids.index(entry["project_id"]),
                                 format_func=lambda pid: project_labels[pid])
        e_description = st.text_input("Activity description", value=entry["description"])
        e_hours = st.number_input("Hours", min_value=0.0, step=0.25,
                                  value=float(entry["hours"]))
        e_billable = st.checkbox("Billable", value=bool(entry["billable"]))

        col1, col2 = st.columns(2)
        if col1.button("💾 Save changes", type="primary"):
            try:
                tracker.update_entry(entry_id, e_project, e_description, e_hours, e_billable)
                st.session_state["entries_message"] = f"Entry #{entry_id} has been updated."
                reset_selection()
                st.rerun()  # closes the dialog
            except ValueError as error:
                st.error(error)
        if col2.button("Cancel"):
            st.rerun()

    @st.dialog("Delete Entry")
    def delete_dialog(entry):
        """Pop-up window to confirm the deletion of one entry (opened with the Delete button)."""
        entry_id = int(entry["entry_id"])
        st.write(f"Do you really want to delete entry #{entry_id}?")
        st.caption(f'{entry["start_time"]} – {entry["person_name"]} – {entry["project_id"]}: '
                   f'{entry["description"]} ({entry["hours"]:.2f} h)')
        st.warning("This cannot be undone.")

        col1, col2 = st.columns(2)
        if col1.button("🗑️ Delete", type="primary"):
            if tracker.delete_entry(entry_id):
                st.session_state["entries_message"] = f"Entry #{entry_id} has been deleted."
            reset_selection()
            st.rerun()  # closes the dialog
        if col2.button("Cancel"):
            st.rerun()

    st.title("Time Entries")
    # Placeholder directly under the title: the totals are filled in further below,
    # because they depend on the filters
    totals_area = st.container()

    # Show the message from the last edit or delete (survives st.rerun())
    if "entries_message" in st.session_state:
        st.success(st.session_state.pop("entries_message"))

    col1, col2 = st.columns(2)
    filter_project = col1.selectbox("Project", ["All"] + project_ids)
    filter_person = col2.selectbox("Person", ["All"] + [p["person_id"] for p in persons])

    entries = tracker.get_entries_with_costs(
        project_id=none_if_all(filter_project),
        person_id=none_if_all(filter_person),
    )

    if not entries:
        st.info("No entries yet.")
    else:
        df = pd.DataFrame(entries)
        # Newest entries first (only in this table, the invoice stays chronological)
        df = df.sort_values(["start_time", "entry_id"], ascending=False)
        df = df[["entry_id", "start_time", "person_name", "role_name", "project_id",
                 "description", "hours", "rate", "cost", "billable"]]
        # column_config only changes the display, the column names in df stay the same
        event = st.dataframe(
            df.assign(billable=df["billable"].astype(bool)),  # 0/1 -> checkbox
            hide_index=True, width="stretch",
            key=f'entries_table_{st.session_state.get("table_version", 0)}',
            on_select="rerun", selection_mode="single-row",
            column_config={
                "entry_id": st.column_config.NumberColumn("Entry ID", format="%d"),
                "start_time": "Start",
                "person_name": "Person",
                "role_name": "Role",
                "project_id": "Project",
                "description": "Activity",
                "hours": st.column_config.NumberColumn("Hours (h)", format="%.2f"),
                "rate": st.column_config.NumberColumn("Rate (€)", format="%.2f"),
                "cost": st.column_config.NumberColumn("Cost (€)", format="%.2f"),
                "billable": st.column_config.CheckboxColumn("Billable"),
            },
        )

        # Edit: select a row in the table, then click the button
        selected = event.selection.rows
        col1, col2, col3, _ = st.columns([1, 1, 1, 2])
        if col1.button("✏️ Edit selected entry", disabled=not selected, width="stretch"):
            edit_dialog(df.iloc[selected[0]])
        if col2.button("🗑️ Delete selected entry", disabled=not selected, width="stretch"):
            delete_dialog(df.iloc[selected[0]])
        col3.download_button("⬇️ Download as CSV", df.to_csv(index=False, sep=";"),
                             file_name="time_entries.csv", width="stretch")

        with totals_area:
            col1, col2 = st.columns(2)
            col1.metric("Total hours", f'{df["hours"].sum():,.2f}', border=True)
            col2.metric("Total costs", f'€ {df["cost"].sum():,.2f}', border=True)


# -----------------------------
# Page 3: Invoice
# -----------------------------
elif page == "Invoice":

    @st.dialog("Edit Customer")
    def customer_dialog(project):
        """Pop-up window to change the customer name and address of a project."""
        st.caption(f'Project {project["project_id"]} – {project["name"]}')
        c_name = st.text_input("Customer name", value=project["customer"])
        c_street = st.text_input("Street and number", value=project["customer_street"] or "")
        col1, col2 = st.columns([1, 2])
        c_zip = col1.text_input("Postal code", value=project["customer_zip"] or "")
        c_city = col2.text_input("City", value=project["customer_city"] or "")
        c_country = st.text_input("Country", value=project["customer_country"] or "")

        col1, col2 = st.columns(2)
        if col1.button("💾 Save changes", type="primary"):
            try:
                tracker.update_customer(project["project_id"], c_name, c_street,
                                        c_zip, c_city, c_country)
                st.session_state["invoice_message"] = (
                    f'Customer of project {project["project_id"]} has been updated.')
                st.rerun()  # closes the dialog
            except ValueError as error:
                st.error(error)
        if col2.button("Cancel"):
            st.rerun()

    st.title("Invoice")

    # Show the message from the last customer change (survives st.rerun())
    if "invoice_message" in st.session_state:
        st.success(st.session_state.pop("invoice_message"))

    col1, col2 = st.columns(2)
    project_id = col1.selectbox("Project", project_ids,
                                format_func=lambda pid: project_labels[pid])
    person_choice = col2.selectbox("Person (optional)",
                                   ["All"] + [p["person_id"] for p in persons])

    invoice = tracker.create_invoice(project_id, none_if_all(person_choice))
    project = invoice["project"]
    totals = invoice["totals"]

    # Customer address: only the parts that are filled in, one line each
    # (the same lines as in the CSV file)
    address = tracker.get_customer_address(project)
    address_text = "".join(f"  \n{line}" for line in address)

    if not invoice["lines"]:
        st.info("No billable entries for this project.")
        if st.button("✏️ Edit customer"):
            customer_dialog(project)
    else:
        with st.container(border=True):
            # Invoice header: customer, project, date and period of the entries
            dates = [line["start_time"][:10] for line in invoice["lines"]]
            col1, col2 = st.columns([3, 1])
            col1.markdown(f'#### INVOICE\n'
                          f'**Customer:** {project["customer"]}{address_text}  \n'
                          f'**Project:** {project["project_id"]} – {project["name"]}  \n'
                          f'**Date:** {invoice["date"]}  \n'
                          f'**Period:** {min(dates)} – {max(dates)}')
            if col2.button("✏️ Edit customer"):
                customer_dialog(project)
            st.divider()
            df = pd.DataFrame(invoice["lines"])
            df["date"] = df["start_time"].str[:10]
            df = df[["date", "description", "person_name", "role_name", "hours", "rate", "cost"]]
            df.columns = ["Date", "Activity", "Person", "Role", "Hours", "Rate (€)", "Amount (€)"]
            st.dataframe(df, hide_index=True, width="stretch", column_config={
                "Hours": st.column_config.NumberColumn(format="%.2f"),
                "Rate (€)": st.column_config.NumberColumn(format="%.2f"),
                "Amount (€)": st.column_config.NumberColumn(format="%.2f"),
            })

            # Totals: labels on the left (bold), amounts next to them, total bigger
            st.divider()
            col1, col2 = st.columns([1, 3])
            col1.markdown("**Total hours:**  \n**Net:**  \n"
                          f"**VAT {VAT_PERCENT} %:**  \n#### Total:")
            col2.markdown(f'{totals["total_hours"]:,.2f} h  \n'
                          f'€ {totals["net"]:,.2f}  \n'
                          f'€ {totals["vat"]:,.2f}  \n'
                          f'#### € {totals["gross"]:,.2f}')

        # Time sheet = only the lines (as before), invoice = header + lines + totals
        col1, col2, _ = st.columns([1, 1, 2])
        col1.download_button("⬇️ Download time sheet (CSV)", df.to_csv(index=False, sep=";"),
                             file_name=f"timesheet_{project_id}.csv", width="stretch")
        col2.download_button("⬇️ Download invoice (CSV)", tracker.create_invoice_csv(invoice),
                             file_name=f"invoice_{project_id}.csv", width="stretch")


# -----------------------------
# Page 4: Dashboard
# -----------------------------
elif page == "Dashboard":
    st.title("Dashboard")

    entries = pd.DataFrame(tracker.get_entries_with_costs())
    if entries.empty:
        st.info("No entries yet.")
        st.stop()

    summary = pd.DataFrame(tracker.get_project_summary())
    monthly = pd.DataFrame(tracker.get_monthly_summary())
    entries["month"] = entries["start_time"].str[:7]

    # --- Filters ---
    col1, col2 = st.columns(2)
    project_filter = col1.selectbox(
        "Project", ["All"] + project_ids,
        format_func=lambda pid: "All projects" if pid == "All" else project_labels[pid])
    all_months = sorted(entries["month"].unique())
    month_filter = col2.multiselect("Months", all_months, default=all_months)

    if project_filter != "All":
        summary = summary[summary["project_id"] == project_filter]
        monthly = monthly[monthly["project_id"] == project_filter]
        entries = entries[entries["project_id"] == project_filter]

    # Same color for each project in every chart
    palette = plt.get_cmap("tab10").colors
    project_colors = {pid: palette[i % 10] for i, pid in enumerate(project_ids)}
    # Same color for each role in every chart (other colors than the projects)
    role_palette = plt.get_cmap("Set2").colors
    role_colors = {role: role_palette[i % 8]
                   for i, role in enumerate(tracker.get_role_names())}

    monthly_filtered = monthly[monthly["month"].isin(month_filter)]
    entries_filtered = entries[entries["month"].isin(month_filter)]

    tab1, tab2, tab3 = st.tabs(["💰 Budget", "📅 Costs per Month", "👥 Hours and Cost by Role"])

    with tab1:
        # --- Budget overview (always total up to today) ---
        overview = tracker.get_budget_overview(none_if_all(project_filter))

        if overview["sold"] == 0:
            st.info("This project has no budget.")
        else:
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Budget sold", f'€ {overview["sold"]:,.0f}', border=True)
            col2.metric("Actual costs", f'€ {overview["actual_costs"]:,.0f}', border=True)
            col3.metric("Remaining", f'€ {overview["remaining"]:,.0f}', border=True)
            col4.metric("Budget used", f'{overview["share"]} %', border=True)

            col1, col2 = st.columns(2)

            # Budget vs. actual costs per project (left half -> same size as the other charts)
            with col1:
                budgeted = summary[summary["budget"].notna()]
                fig, ax = plt.subplots()
                ax.barh(budgeted["project_id"], budgeted["budget"], color=BUDGET_COLOR)
                ax.barh(budgeted["project_id"], budgeted["cost"], height=0.5,
                        color=[STATUS_COLORS[status] for status in budgeted["status"]])
                for _, row in budgeted.iterrows():
                    share = round(row["cost"] / row["budget"] * 100, 1)
                    ax.text(max(row["cost"], row["budget"]) * 1.01, row["project_id"],
                            f"{share} %", va="center")
                ax.set_xlim(0, max(budgeted["budget"].max(), budgeted["cost"].max()) * 1.2)
                ax.set_xlabel("EUR")
                ax.set_title("Budget vs. Actual Costs")
                keep_bars_narrow(ax, len(budgeted), 4, axis="y", reverse=True)  # P001 on top
                # Legend: grey = budget, colors = status of the actual costs (traffic light)
                legend = [
                    Patch(color=BUDGET_COLOR, label="Budget"),
                    Patch(color=STATUS_COLORS["ok"],
                          label=f"Actual costs: ok (< {WARNING_PERCENT} %)"),
                    Patch(color=STATUS_COLORS["warning"],
                          label=f"Actual costs: warning ({WARNING_PERCENT}–100 %)"),
                    Patch(color=STATUS_COLORS["exceeded"],
                          label="Actual costs: exceeded (> 100 %)"),
                ]
                ax.legend(handles=legend, loc="upper center", bbox_to_anchor=(0.5, -0.18),
                          ncol=2, fontsize=8, frameon=False)
                show_chart(fig)

            # Budget warnings (right half)
            with col2:
                for _, row in summary.iterrows():
                    if row["status"] == "warning":
                        st.warning(f'{row["name"]}: over {WARNING_PERCENT} % of the budget used.')
                    elif row["status"] == "exceeded":
                        st.error(f'{row["name"]}: budget exceeded!')

    with tab2:
        # --- Monthly view ---
        if monthly_filtered.empty:
            st.info("No entries for the selected months.")
        else:
            col1, col2 = st.columns(2)

            with col1:
                pivot = monthly_filtered.pivot_table(index="month", columns="project_id",
                                                     values="cost", aggfunc="sum", fill_value=0)
                fig, ax = plt.subplots()
                pivot.plot(kind="bar", stacked=True, ax=ax,
                           color=[project_colors[pid] for pid in pivot.columns])
                ax.set_xlabel("")
                ax.set_ylabel("EUR")
                ax.tick_params(axis="x", rotation=0)
                ax.legend(title="Project")
                show_chart(fig)

            with col2:
                # Cumulative share of the budget per month
                with_budget = monthly_filtered[monthly_filtered["cumulative_share"].notna()]
                fig, ax = plt.subplots()
                for project_id, group in with_budget.groupby("project_id"):
                    ax.plot(group["month"], group["cumulative_share"], marker="o",
                            label=project_id, color=project_colors[project_id])
                ax.axhline(WARNING_PERCENT, color=STATUS_COLORS["warning"], linestyle="--",
                           linewidth=1)
                ax.axhline(100, color=STATUS_COLORS["exceeded"], linestyle="--", linewidth=1)
                ax.set_ylabel("% of budget used (cumulative)")
                if not with_budget.empty:
                    ax.legend(title="Project")
                show_chart(fig)

            table = monthly_filtered.rename(columns={
                "project_id": "Project", "month": "Month", "hours": "Hours", "cost": "Cost (€)",
                "budget_share": "% of budget (month)", "cumulative_cost": "Cost total (€)",
                "cumulative_share": "% of budget (total)"})
            st.dataframe(table, hide_index=True, width="stretch", column_config={
                "Hours": st.column_config.NumberColumn(format="%.2f"),
                "Cost (€)": st.column_config.NumberColumn(format="%.2f"),
                "Cost total (€)": st.column_config.NumberColumn(format="%.2f"),
                "% of budget (month)": st.column_config.NumberColumn(format="%.1f"),
                "% of budget (total)": st.column_config.NumberColumn(format="%.1f"),
            })

    with tab3:
        # --- Hours and costs by role (selected project and months) ---
        if entries_filtered.empty:
            st.info("No entries for the selected months.")
        else:
            role_summary = tracker.get_role_summary(none_if_all(project_filter), month_filter)
            roles = pd.DataFrame.from_dict(role_summary, orient="index").sort_index()
            col1, col2 = st.columns(2)

            with col1:
                hours = entries_filtered.groupby("project_id")["hours"].sum()
                fig, ax = plt.subplots()
                ax.bar(hours.index, hours.values, width=0.6,
                       color=[project_colors[pid] for pid in hours.index])
                keep_bars_narrow(ax, len(hours), 5)
                ax.set_ylabel("Hours")
                ax.set_title("Hours per Project")
                show_chart(fig)

            with col2:
                fig, ax = plt.subplots()
                ax.pie(roles["hours"], autopct="%1.0f%%",
                       colors=[role_colors[role] for role in roles.index])
                ax.legend(roles.index, loc="center left", bbox_to_anchor=(1, 0.5), frameon=False)
                ax.set_title("Hours by Role")
                show_chart(fig)

            col1, col2 = st.columns(2)

            with col1:
                costs = roles["cost"].sort_values()  # biggest bar on top
                fig, ax = plt.subplots()
                ax.barh(costs.index, costs.values, height=0.6,
                        color=[role_colors[role] for role in costs.index])
                for role, cost in costs.items():
                    ax.text(cost * 1.01, role, f"€ {cost:,.0f}", va="center", fontsize=9)
                ax.set_xlim(0, costs.max() * 1.25)
                keep_bars_narrow(ax, len(costs), len(role_colors), axis="y")
                ax.set_xlabel("EUR")
                ax.set_title("Costs per Role")
                show_chart(fig)
