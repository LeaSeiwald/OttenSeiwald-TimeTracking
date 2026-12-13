# OttenSeiwald-TimeTracking Documentation
Time Tracking Program in Python for Programming (FHTW 2026/27)

# Project Description
User Stories

What is your project about?
project-oriented time-tracking application for small teams and companies. 
Users enter their personal ID, choose a project ID and then either start or stop a timer or put in their working-hours manually for a specific activity. 
All entries are stored in a database. 

Personal IDs are assigned to a person with their role (e.g. Consultant, Developer, Project Manager). 
Each role has its own hourly rate, so the costs of every entry can be calculated automatically. 
At the end of a project, the user can generate customer invoices that list the activities with descriptions, hours and costs per project or person.

Core features
•	User interface with personal ID entry, project ID selection, activity description, start/stop buttons and working-hour entry fields
•	Hourly rates defined per role 
•	Persistent storage of all time entries in a database
•	Automatic cost calculation per entry, per project and per person
•	Invoice generation per project, listing activity descriptions, hours, rates and total amount
•	Unit tests for the core logic (duration and cost calculation, hourly rate assignment, invoice totals)
•	Dashboard showing charts of hours worked and costs per project, as well as distribution by role

Optional features
•	Working time tracking: daily and weekly working hours, overtime and breaks, separate     from billable project time
•	Project budgets: a defined budget per project, with a warning when e.g. 80 % is used
•	Billable vs. non-billable time: e.g. internal meetings that are tracked but not invoiced
•	Export: invoices as PDF, time entries as Excel


# Time Tracker – Project Documentation

Project-oriented time tracking and invoicing for small teams.
**Python 3 · Streamlit · SQLite · pandas · matplotlib · unittest**

## 1. Function

Employees identify themselves with their **personal ID**, choose a **project**, describe the **activity** and either **start/stop a timer** or enter **hours manually**. Every person has a **role** (e.g. Developer, Consultant), every role has an **hourly rate**, so the **cost of each entry** is calculated automatically. All data is stored permanently in an SQLite database.

| Page | What the user can do |
|---|---|
|**Time Tracking** | log in with personal ID · start/stop timer (live display h:mm:ss, one timer per person) · manual entry with date and hours · billable yes/no |
|**Entries** | filter by project/person · total hours and costs · select a row to **edit** or **delete** (with confirmation) · CSV export |
|**Invoice** | invoice per project (optionally per person): customer with address, project, date, period, line items, **net, VAT 20 %, total** · edit customer · **Download time sheet (CSV)** · **Download invoice (CSV)**  |
|**Dashboard** | filters by project and month · **Budget**: sold budget vs. actual costs with traffic-light status and 80 % warning · **Costs per Month**: stacked costs, cumulative budget use · **Hours and Cost by Role**: hours per project, hours by role, costs per role |

## 2. What we did

- **Layered architecture** with one responsibility per file (separation of concerns): user interface, business logic, pure calculations and data access are separated, so the logic is testable without a browser or the real database.
- **Relational database** with four tables (roles, persons, projects, time entries).
- **Business rules and validation**: empty description, hours ≤ 0, unknown person/project/entry, a second running timer, editing a running timer, empty customer name (clear error messages instead of crashes).
- **Example data generator** (`seed_data.py`)
- **42 unit tests** (`unittest`) for durations, rates, costs, invoice totals and CSV, budget status, timer, manual entries, editing, deleting and example data – each test uses its own temporary database.

## 3. How it works

### Architecture (3 layers)

| File | Layer | Responsibility |
|---|---|---|
| `app.py` | presentation | Streamlit pages, forms, tables, charts – calls only `tracker.py` |
| `tracker.py` | business logic | rules and checks: timer, entries, invoice, statistics |
| `calculations.py` | calculation | pure functions: duration, cost, VAT, budget share |
| `database.py` | data access | all SQL statements (SQLite) |
| `seed_data.py` | data | example data on first start |
| `tests/` | quality | 42 unit tests (22 + 20) |

### Database (relational schema)

```mermaid
erDiagram
    ROLES ||--o{ PERSONS : "1:n"
    PERSONS ||--o{ TIME_ENTRIES : "1:n"
    PROJECTS ||--o{ TIME_ENTRIES : "1:n"
    ROLES {
        TEXT role_name PK
        REAL hourly_rate
    }
    PERSONS {
        TEXT person_id PK
        TEXT name
        TEXT role_name FK
    }
    PROJECTS {
        TEXT project_id PK
        TEXT name
        TEXT customer
        REAL budget
        TEXT customer_street
        TEXT customer_zip
        TEXT customer_city
        TEXT customer_country
    }
    TIME_ENTRIES {
        INTEGER entry_id PK
        TEXT person_id FK
        TEXT project_id FK
        TEXT description
        TEXT start_time
        TEXT end_time
        REAL hours
        REAL rate
        INTEGER billable
    }
```

| Table | Primary key | Columns / foreign keys | Relation |
|---|---|---|---|
| `roles` | `role_name` | `hourly_rate` | 1 role : n persons |
| `persons` | `person_id` | `name`, `role_name` → roles | 1 person : n entries |
| `projects` | `project_id` | `name`, `customer`, `budget`, `customer_street`, `customer_zip`, `customer_city`, `customer_country` | 1 project : n entries |
| `time_entries` | `entry_id` | `person_id` → persons, `project_id` → projects, `description`, `start_time`, `end_time`, `hours`, `rate`, `billable` | resolves persons n : m projects |


### Important notes 
- Start the app with `streamlit run app.py`, not with `python app.py` or the Run button in VS Code.
- The tests never touch `timetracker.db`; they create and delete their own temporary databases.
- The example data is added automatically on the first start (empty database). To start fresh: stop the app, delete `timetracker.db` and start the app again.
- To look into `timetracker.db` in VS Code, the extension **SQLite Viewer** is recommended (optional, not a Python package).
- CSV files use `;` as separator and `.` as decimal point.

## 4. Project structure

```text
timetracker/
├── app.py                    user interface (Streamlit)
├── tracker.py                business logic
├── calculations.py           calculations (no database, no UI)
├── database.py               SQLite access
├── seed_data.py              example data
├── requirements.txt          external libraries
├── .streamlit/config.toml    colour scheme
├── tests/
│   ├── test_calculations.py  22 tests
│   └── test_tracker.py       20 tests
└── timetracker.db            database (created on first start)
```