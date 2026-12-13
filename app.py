"""
app.py
Frontend of the time tracker, built with Streamlit.
Start with:  streamlit run app.py
The browser opens automatically (http://localhost:8501).

Note: Streamlit runs this whole file again after EVERY click.
That's why all data lives in the database, not in normal variables.
"""

from datetime import date, datetime

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

import database
import tracker
from seed_data import seed
from calculations import parse_datetime

# -----------------------------
# Setup
# -----------------------------
st.set_page_config(page_title="Time Tracker", page_icon="⏱️", layout="wide")

# one style for all charts (same size, no top/right frame, light grid)
plt.rcParams.update({
    "figure.figsize": (6, 4),
    "font.size": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.3,
    "axes.axisbelow": True,
    "axes.titleweight": "bold",
})

database.create_tables()
if not database.get_persons():  # first start: add example data
    seed()

persons = database.get_persons()
projects = database.get_projects()
project_ids = [p["project_id"] for p in projects]
project_labels = {p["project_id"]: f'{p["project_id"]} – {p["name"]}' for p in projects}

st.sidebar.title("⏱️ Time Tracker")
st.sidebar.caption("Project time tracking & invoicing")
page_icons = {"Time tracking": "⏱️ Time tracking", "Entries": "📋 Entries",
              "Invoice": "🧾 Invoice", "Dashboard": "📊 Dashboard"}
page = st.sidebar.radio("Navigation", list(page_icons), format_func=lambda p: page_icons[p])


# -----------------------------
# Page 1: Time tracking
# -----------------------------
if page == "Time tracking":
    st.title("Time tracking")

    person_id = st.text_input("Personal ID", placeholder="e.g. E001")
    person = database.get_person(person_id) if person_id else None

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
            minutes = int((datetime.now() - started).total_seconds() // 60)
            col1, col2 = st.columns([1, 2])
            col1.metric("⏱️ Running for", f"{minutes // 60} h {minutes % 60:02d} min", border=True)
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
        st.subheader("Manual entry")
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

    @st.dialog("Edit entry")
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
                st.rerun()  # closes the dialog
            except ValueError as error:
                st.error(error)
        if col2.button("Cancel"):
            st.rerun()

    st.title("Time entries")

    # Show the message from the last edit or delete (survives st.rerun())
    if "entries_message" in st.session_state:
        st.success(st.session_state.pop("entries_message"))

    col1, col2 = st.columns(2)
    filter_project = col1.selectbox("Project", ["All"] + project_ids)
    filter_person = col2.selectbox("Person", ["All"] + [p["person_id"] for p in persons])

    entries = tracker.get_entries_with_costs(
        project_id=None if filter_project == "All" else filter_project,
        person_id=None if filter_person == "All" else filter_person,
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
            hide_index=True, width="stretch", key="entries_table",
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
        if st.button("✏️ Edit selected entry", disabled=not selected):
            edit_dialog(df.iloc[selected[0]])

        col1, col2 = st.columns(2)
        col1.metric("Total hours", f'{df["hours"].sum():.2f}', border=True)
        col2.metric("Total costs", f'€ {df["cost"].sum():,.2f}', border=True)

        st.download_button("Download as CSV", df.to_csv(index=False, sep=";"),
                           file_name="time_entries.csv")

        with st.expander("Delete an entry"):
            # value=None -> field starts empty, so no entry is deleted by accident
            delete_id = st.number_input("Entry ID", min_value=1, step=1, value=None,
                                        placeholder="e.g. 42")
            if st.button("Delete"):
                if delete_id is None:
                    st.error("Please enter an entry ID.")
                elif database.delete_entry(int(delete_id)):
                    st.session_state["entries_message"] = f"Entry #{int(delete_id)} has been deleted."
                    st.rerun()
                else:
                    st.error(f"Entry #{int(delete_id)} does not exist.")


# -----------------------------
# Page 3: Invoice
# -----------------------------
elif page == "Invoice":

    @st.dialog("Edit customer")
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

    invoice = tracker.create_invoice(
        project_id, None if person_choice == "All" else person_choice)
    project = invoice["project"]
    totals = invoice["totals"]

    # Customer address: only the parts that are filled in, one line each
    zip_and_city = f'{project["customer_zip"] or ""} {project["customer_city"] or ""}'.strip()
    address = [project["customer_street"], zip_and_city, project["customer_country"]]
    address_text = "".join(f"  \n{line}" for line in address if line)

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

            col1, col2 = st.columns([2, 1])
            col2.markdown(f'| | |\n|:--|--:|\n'
                          f'| Total hours | {totals["total_hours"]:.2f} h |\n'
                          f'| Net | € {totals["net"]:,.2f} |\n'
                          f'| VAT 20 % | € {totals["vat"]:,.2f} |\n'
                          f'| **Total** | **€ {totals["gross"]:,.2f}** |')

        st.download_button("Download invoice (CSV)", df.to_csv(index=False, sep=";"),
                           file_name=f"invoice_{project_id}.csv")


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

    monthly_filtered = monthly[monthly["month"].isin(month_filter)]
    entries_filtered = entries[entries["month"].isin(month_filter)]

    tab1, tab2, tab3 = st.tabs(["💰 Budget", "📅 Costs per month", "👥 Hours and roles"])

    with tab1:
        # --- Budget overview (always total up to today) ---
        overview = tracker.get_budget_overview(
            None if project_filter == "All" else project_filter)

        if overview["sold"] == 0:
            st.info("This project has no budget.")
        else:
            col1, col2, col3, col4 = st.columns(4)
            col1.metric("Budget sold", f'€ {overview["sold"]:,.0f}', border=True)
            col2.metric("Already worked", f'€ {overview["worked"]:,.0f}', border=True)
            col3.metric("Remaining", f'€ {overview["remaining"]:,.0f}', border=True)
            col4.metric("Budget used", f'{overview["share"]} %', border=True)

            col1, col2 = st.columns(2)

            # Budget vs. worked per project (left half -> same size as the other charts)
            with col1:
                budgeted = summary[summary["budget"].notna()]
                colors = {"ok": "#55A868", "warning": "#DD8452", "exceeded": "#C44E52"}
                fig, ax = plt.subplots()
                ax.barh(budgeted["project_id"], budgeted["budget"], color="#DDDDDD", label="Budget")
                ax.barh(budgeted["project_id"], budgeted["cost"],
                        color=[colors[s] for s in budgeted["status"]], height=0.5, label="Worked")
                for _, row in budgeted.iterrows():
                    share = round(row["cost"] / row["budget"] * 100, 1)
                    ax.text(max(row["cost"], row["budget"]) * 1.01, row["project_id"],
                            f"{share} %", va="center")
                ax.set_xlim(0, max(budgeted["budget"].max(), budgeted["cost"].max()) * 1.2)
                ax.set_xlabel("EUR")
                ax.set_title("Budget vs. worked")
                # Always room for at least 4 bars -> a single bar stays narrow and centered
                slots = max(len(budgeted), 4)
                padding = (slots - len(budgeted)) / 2
                ax.set_ylim(len(budgeted) - 0.5 + padding, -0.5 - padding)  # reversed: P001 on top
                ax.legend(loc="lower right")
                st.pyplot(fig)

            # Budget warnings (right half)
            with col2:
                for _, row in summary.iterrows():
                    if row["status"] == "warning":
                        st.warning(f'{row["name"]}: over 80 % of the budget used.')
                    elif row["status"] == "exceeded":
                        st.error(f'{row["name"]}: budget exceeded!')

    with tab2:
        # --- Monthly view ---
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
            st.pyplot(fig)

        with col2:
            # Cumulative share of the budget per month
            with_budget = monthly_filtered[monthly_filtered["cumulative_share"].notna()]
            fig, ax = plt.subplots()
            for project_id, group in with_budget.groupby("project_id"):
                ax.plot(group["month"], group["cumulative_share"], marker="o",
                        label=project_id, color=project_colors[project_id])
            ax.axhline(80, color="#DD8452", linestyle="--", linewidth=1)
            ax.axhline(100, color="#C44E52", linestyle="--", linewidth=1)
            ax.set_ylabel("% of budget used (cumulative)")
            if not with_budget.empty:
                ax.legend(title="Project")
            st.pyplot(fig)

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
        # --- Hours and roles (selected months) ---
        col1, col2 = st.columns(2)

        with col1:
            hours = entries_filtered.groupby("project_id")["hours"].sum()
            fig, ax = plt.subplots()
            ax.bar(hours.index, hours.values, width=0.6,
                   color=[project_colors[pid] for pid in hours.index])
            # Always room for at least 5 bars -> a single bar stays narrow and centered
            slots = max(len(hours), 5)
            padding = (slots - len(hours)) / 2
            ax.set_xlim(-0.5 - padding, len(hours) - 0.5 + padding)
            ax.set_ylabel("Hours")
            ax.set_title("Hours per project")
            st.pyplot(fig)

        with col2:
            roles = entries_filtered.groupby("role_name")["hours"].sum()
            fig, ax = plt.subplots()
            ax.pie(roles.values, labels=roles.index, autopct="%1.0f%%")
            ax.set_title("Hours by role")
            st.pyplot(fig)
