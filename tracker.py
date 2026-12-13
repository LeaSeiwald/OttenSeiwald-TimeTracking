"""
tracker.py
Business logic: start/stop timer, manual entries, invoices, statistics.
Connects calculations.py (math) with database.py (storage).
The frontend (app.py) only calls functions from this file.
"""

import csv
import io  # input / output in memory (CSV text)
from datetime import datetime, timedelta

import database
from seed_data import seed
from calculations import (
    VAT_RATE, calculate_duration_hours, calculate_cost, calculate_invoice_totals,
    get_rate_for_role, check_budget_status, sum_costs_by,
    parse_datetime, format_datetime, calculate_budget_share, get_month,
)


def _get_person_and_rate(person_id, db_path):
    """Helper: check the person ID and look up the hourly rate of their role."""
    person = database.get_person(person_id, db_path)
    if person is None:
        raise ValueError(f"Unknown personal ID '{person_id}'.")
    rate = get_rate_for_role(person["role_name"], database.get_rates(db_path))
    return person, rate


def _check_project(project_id, db_path):
    if database.get_project(project_id, db_path) is None:
        raise ValueError(f"Unknown project ID '{project_id}'.")


# -----------------------------
# Setup and master data
# (app.py uses only this file, never database.py directly)
# -----------------------------
def prepare_database(db_path=database.DB_PATH):
    """Create the tables. On the very first start also add the example data."""
    database.create_tables(db_path)
    if not database.get_persons(db_path):
        seed(db_path)


def get_persons(db_path=database.DB_PATH):
    return database.get_persons(db_path)


def get_person(person_id, db_path=database.DB_PATH):
    return database.get_person(person_id, db_path)


def get_projects(db_path=database.DB_PATH):
    return database.get_projects(db_path)


def get_role_names(db_path=database.DB_PATH):
    """All role names in alphabetical order."""
    return sorted(database.get_rates(db_path))


# -----------------------------
# Timer
# -----------------------------
def start_timer(person_id, project_id, description, billable=True,
                now=None, db_path=database.DB_PATH):
    """Start a timer. Only one running timer per person. Returns the new entry ID."""
    if not description.strip():
        raise ValueError("Please enter an activity description.")
    person, rate = _get_person_and_rate(person_id, db_path)
    _check_project(project_id, db_path)
    if database.get_running_entry(person_id, db_path):
        raise ValueError("A timer is already running for this person.")

    now = now or datetime.now()  # 'now' can be passed in for testing
    return database.insert_entry(
        person_id, project_id, description, format_datetime(now),
        None, None, rate, billable, db_path,
    )


def stop_timer(person_id, now=None, db_path=database.DB_PATH):
    """Stop the running timer of a person and return the tracked hours."""
    entry = database.get_running_entry(person_id, db_path)
    if entry is None:
        raise ValueError("No running timer for this person.")

    now = now or datetime.now()
    start = parse_datetime(entry["start_time"])
    hours = calculate_duration_hours(start, now)
    database.finish_entry(entry["entry_id"], format_datetime(now), hours, db_path)
    return hours


def get_running_timer(person_id, db_path=database.DB_PATH):
    return database.get_running_entry(person_id, db_path)


# -----------------------------
# Manual entry
# -----------------------------
def add_manual_entry(person_id, project_id, description, work_date, hours,
                     billable=True, db_path=database.DB_PATH):
    """Add worked hours manually for a date (datetime.date)."""
    if not description.strip():
        raise ValueError("Please enter an activity description.")
    if hours <= 0:
        raise ValueError("Hours must be greater than 0.")
    person, rate = _get_person_and_rate(person_id, db_path)
    _check_project(project_id, db_path)

    start = datetime(work_date.year, work_date.month, work_date.day, 0, 0, 0)
    return database.insert_entry(
        person_id, project_id, description, format_datetime(start),
        format_datetime(start), hours, rate, billable, db_path,
    )


# -----------------------------
# Edit entry
# -----------------------------
def update_entry(entry_id, project_id, description, hours, billable=True,
                 db_path=database.DB_PATH):
    """
    Change an existing entry. The start time stays the same,
    the end time is moved so that it matches the new hours.
    """
    if not description.strip():
        raise ValueError("Please enter an activity description.")
    if hours <= 0:
        raise ValueError("Hours must be greater than 0.")
    _check_project(project_id, db_path)
    entry = database.get_entry(entry_id, db_path)
    if entry is None:
        raise ValueError(f"Entry #{entry_id} does not exist.")
    if entry["end_time"] is None:
        raise ValueError("A running timer cannot be edited. Please stop it first.")

    start = parse_datetime(entry["start_time"])
    end = start + timedelta(hours=hours)
    database.update_entry(entry_id, project_id, description, format_datetime(end),
                          hours, billable, db_path)


# -----------------------------
# Delete entry
# -----------------------------
def delete_entry(entry_id, db_path=database.DB_PATH):
    """Delete an entry. Returns True if it existed, otherwise False."""
    return database.delete_entry(entry_id, db_path)


# -----------------------------
# Customer
# -----------------------------
def update_customer(project_id, customer, street="", zip_code="", city="", country="",
                    db_path=database.DB_PATH):
    """Change the customer name and address of a project. The name is required."""
    if not customer.strip():
        raise ValueError("Please enter a customer name.")
    _check_project(project_id, db_path)
    database.update_customer(project_id, customer.strip(), street.strip(),
                             zip_code.strip(), city.strip(), country.strip(), db_path)


# -----------------------------
# Entries with costs
# -----------------------------
def get_entries_with_costs(project_id=None, person_id=None, db_path=database.DB_PATH):
    """Return finished entries, each with an extra 'cost' field."""
    entries = database.get_finished_entries(project_id, person_id, db_path)
    for entry in entries:
        entry["cost"] = calculate_cost(entry["hours"], entry["rate"])
    return entries


# -----------------------------
# Invoice
# -----------------------------
def create_invoice(project_id, person_id=None, db_path=database.DB_PATH):
    """
    Build the data of a customer invoice for a project
    (optionally only for one person). Only billable entries are invoiced.
    """
    project = database.get_project(project_id, db_path)
    if project is None:
        raise ValueError(f"Unknown project ID '{project_id}'.")

    entries = get_entries_with_costs(project_id, person_id, db_path)
    billable_entries = [e for e in entries if e["billable"]]

    return {
        "project": project,
        "date": datetime.now().strftime("%d.%m.%Y"),
        "lines": billable_entries,
        "totals": calculate_invoice_totals(billable_entries),
    }


def get_customer_address(project):
    """Address lines of the customer, only the filled-in parts: ['Ringstraße 1', '1010 Wien']."""
    zip_and_city = f'{project["customer_zip"] or ""} {project["customer_city"] or ""}'.strip()
    lines = [project["customer_street"], zip_and_city, project["customer_country"]]
    return [line for line in lines if line]


def create_invoice_csv(invoice):
    """
    Return the invoice (from create_invoice) as CSV text, separator ';':
    header (customer, address, project, date, period), all lines, then the totals.
    Only plain values, no formulas -> the file shows exactly the amounts of the invoice.
    """
    project = invoice["project"]
    totals = invoice["totals"]
    dates = [line["start_time"][:10] for line in invoice["lines"]]
    address = get_customer_address(project)

    buffer = io.StringIO()  # the csv module writes into a "file" in memory
    writer = csv.writer(buffer, delimiter=";", lineterminator="\n")

    # Header
    writer.writerow(["INVOICE"])
    writer.writerow(["Customer", project["customer"]])
    if address:
        writer.writerow(["Address", ", ".join(address)])
    writer.writerow(["Project", f'{project["project_id"]} – {project["name"]}'])
    writer.writerow(["Date", invoice["date"]])
    if dates:
        writer.writerow(["Period", f"{min(dates)} – {max(dates)}"])
    writer.writerow([])

    # Lines
    writer.writerow(["Date", "Activity", "Person", "Role", "Hours", "Rate (€)", "Amount (€)"])
    for line in invoice["lines"]:
        writer.writerow([line["start_time"][:10], line["description"], line["person_name"],
                         line["role_name"], f'{line["hours"]:.2f}', f'{line["rate"]:.2f}',
                         f'{line["cost"]:.2f}'])
    writer.writerow([])

    # Totals: label in the column "Rate (€)", amount in the column "Amount (€)"
    empty = [""] * 5
    writer.writerow(empty + ["Total hours", f'{totals["total_hours"]:.2f}'])
    writer.writerow(empty + ["Net", f'{totals["net"]:.2f}'])
    writer.writerow(empty + [f"VAT {round(VAT_RATE * 100)} %", f'{totals["vat"]:.2f}'])
    writer.writerow(empty + ["Total", f'{totals["gross"]:.2f}'])
    return buffer.getvalue()


# -----------------------------
# Statistics for the dashboard
# -----------------------------
def get_project_summary(db_path=database.DB_PATH):
    """Hours, costs and budget status per project."""
    entries = get_entries_with_costs(db_path=db_path)
    sums = sum_costs_by(entries, "project_id")

    summary = []
    for project in database.get_projects(db_path):
        used = sums.get(project["project_id"], {"hours": 0, "cost": 0})
        summary.append({
            "project_id": project["project_id"],
            "name": project["name"],
            "hours": round(used["hours"], 2),
            "cost": round(used["cost"], 2),
            "budget": project["budget"],
            "status": check_budget_status(used["cost"], project["budget"]),
        })
    return summary


def get_role_summary(project_id=None, months=None, db_path=database.DB_PATH):
    """
    Hours and costs per role, optionally only for one project and/or
    some months (list like ['2026-11', '2026-12']).
    """
    entries = get_entries_with_costs(project_id=project_id, db_path=db_path)
    if months is not None:
        entries = [e for e in entries if get_month(e["start_time"]) in months]
    return sum_costs_by(entries, "role_name")


def get_monthly_summary(project_id=None, db_path=database.DB_PATH):
    """
    Hours and costs per project and month, including the share of the budget
    used in that month and the cumulative share up to that month.
    """
    entries = get_entries_with_costs(project_id=project_id, db_path=db_path)
    budgets = {p["project_id"]: p["budget"] for p in database.get_projects(db_path)}

    # 1) sum up per (project, month)
    sums = {}
    for entry in entries:
        key = (entry["project_id"], get_month(entry["start_time"]))
        if key not in sums:
            sums[key] = {"hours": 0, "cost": 0}
        sums[key]["hours"] += entry["hours"]
        sums[key]["cost"] += entry["cost"]

    # 2) add budget shares (sorted -> months in the right order per project)
    result = []
    cumulative = {}
    for project, month in sorted(sums):
        cost = round(sums[(project, month)]["cost"], 2)
        cumulative[project] = cumulative.get(project, 0) + cost
        budget = budgets[project]
        result.append({
            "project_id": project,
            "month": month,
            "hours": round(sums[(project, month)]["hours"], 2),
            "cost": cost,
            "budget_share": calculate_budget_share(cost, budget),
            "cumulative_cost": round(cumulative[project], 2),
            "cumulative_share": calculate_budget_share(cumulative[project], budget),
        })
    return result


def get_budget_overview(project_id=None, db_path=database.DB_PATH):
    """
    Sold budget vs. actual costs, for all projects with a budget
    (or only one project).
    """
    projects = [p for p in get_project_summary(db_path) if p["budget"]]
    if project_id:
        projects = [p for p in projects if p["project_id"] == project_id]

    sold = sum(p["budget"] for p in projects)
    actual_costs = round(sum(p["cost"] for p in projects), 2)
    return {
        "sold": sold,
        "actual_costs": actual_costs,
        "remaining": round(sold - actual_costs, 2),
        "share": calculate_budget_share(actual_costs, sold),
        "status": check_budget_status(actual_costs, sold),
    }
