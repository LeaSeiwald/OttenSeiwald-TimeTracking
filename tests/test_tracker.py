"""
Tests for tracker.py (with a real, but temporary database).
setUp() creates a fresh test database before EVERY test,
tearDown() deletes it afterwards -> your real data is never touched.
"""

import csv
import io
import os
import sqlite3
import unittest
from datetime import date, datetime

import database
import seed_data
import tracker
from seed_data import seed

TEST_DB = "test_timetracker.db"


class TestTracker(unittest.TestCase):
    def setUp(self):
        if os.path.exists(TEST_DB):
            os.remove(TEST_DB)
        seed(TEST_DB, with_entries=False)  # E002 = Developer (90 EUR/h), P001 = project

    def tearDown(self):
        os.remove(TEST_DB)

    def test_start_and_stop_timer(self):
        start = datetime(2026, 11, 10, 9, 0)
        stop = datetime(2026, 11, 10, 10, 30)
        tracker.start_timer("E002", "P001", "Coding", now=start, db_path=TEST_DB)
        hours = tracker.stop_timer("E002", now=stop, db_path=TEST_DB)
        self.assertEqual(hours, 1.5)

        entries = tracker.get_entries_with_costs(db_path=TEST_DB)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["cost"], 135.0)  # 1.5 h * 90

    def test_second_timer_not_allowed(self):
        tracker.start_timer("E002", "P001", "Coding", db_path=TEST_DB)
        with self.assertRaises(ValueError):
            tracker.start_timer("E002", "P001", "More coding", db_path=TEST_DB)

    def test_stop_without_timer_raises(self):
        with self.assertRaises(ValueError):
            tracker.stop_timer("E002", db_path=TEST_DB)

    def test_unknown_person_raises(self):
        with self.assertRaises(ValueError):
            tracker.start_timer("X999", "P001", "Coding", db_path=TEST_DB)

    def test_manual_entry_uses_role_rate(self):
        tracker.add_manual_entry("E001", "P001", "Planning", date(2026, 11, 10), 2,
                                 db_path=TEST_DB)
        entries = tracker.get_entries_with_costs(db_path=TEST_DB)
        self.assertEqual(entries[0]["rate"], 120.0)  # Project Manager
        self.assertEqual(entries[0]["cost"], 240.0)

    def test_manual_entry_zero_hours_raises(self):
        with self.assertRaises(ValueError):
            tracker.add_manual_entry("E001", "P001", "Planning", date(2026, 11, 10), 0,
                                     db_path=TEST_DB)

    def test_invoice_only_billable(self):
        tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 11, 10), 2,
                                 db_path=TEST_DB)
        tracker.add_manual_entry("E002", "P001", "Internal meeting", date(2026, 11, 10), 1,
                                 billable=False, db_path=TEST_DB)
        invoice = tracker.create_invoice("P001", db_path=TEST_DB)
        self.assertEqual(len(invoice["lines"]), 1)
        self.assertEqual(invoice["totals"]["net"], 180.0)
        self.assertEqual(invoice["totals"]["gross"], 216.0)

    def test_invoice_csv_has_header_lines_and_totals(self):
        tracker.update_customer("P001", "Muster GmbH", "Ringstrasse 1", "1010", "Wien",
                                "Austria", db_path=TEST_DB)
        tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 11, 10), 2,
                                 db_path=TEST_DB)
        tracker.add_manual_entry("E002", "P001", "Internal meeting", date(2026, 11, 12), 1,
                                 billable=False, db_path=TEST_DB)
        tracker.add_manual_entry("E002", "P001", "Testing; fixing", date(2026, 11, 12), 1,
                                 db_path=TEST_DB)
        invoice = tracker.create_invoice("P001", db_path=TEST_DB)
        rows = list(csv.reader(io.StringIO(tracker.create_invoice_csv(invoice)),
                               delimiter=";"))

        self.assertEqual(rows[0], ["INVOICE"])
        self.assertEqual(rows[1], ["Customer", "Muster GmbH"])
        self.assertEqual(rows[2], ["Address", "Ringstrasse 1, 1010 Wien, Austria"])
        self.assertEqual(rows[3], ["Project", "P001 – Webshop Relaunch"])
        self.assertEqual(rows[5], ["Period", "2026-11-10 – 2026-11-12"])
        self.assertIn(["2026-11-10", "Coding", "Max Gruber", "Developer", "2.00", "90.00",
                       "180.00"], rows)
        self.assertIn("Testing; fixing", rows[-6])  # ';' in a text does not break the row
        self.assertNotIn("Internal meeting", str(rows))  # not billable -> not invoiced
        self.assertEqual(rows[-4][5:], ["Total hours", "3.00"])
        self.assertEqual(rows[-3][5:], ["Net", "270.00"])
        self.assertEqual(rows[-2][5:], ["VAT 20 %", "54.00"])
        self.assertEqual(rows[-1][5:], ["Total", "324.00"])

    def test_invoice_csv_without_address_has_no_address_row(self):
        tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 11, 10), 2,
                                 db_path=TEST_DB)
        invoice = tracker.create_invoice("P001", db_path=TEST_DB)
        rows = list(csv.reader(io.StringIO(tracker.create_invoice_csv(invoice)),
                               delimiter=";"))
        self.assertEqual(rows[2][0], "Project")
        self.assertNotIn("Address", [row[0] for row in rows if row])

    def test_short_timer_counts_minutes(self):
        start = datetime(2026, 11, 10, 9, 0, 0)
        stop = datetime(2026, 11, 10, 9, 2, 10)  # 2 min 10 s -> 3 minutes
        tracker.start_timer("E002", "P001", "Quick fix", now=start, db_path=TEST_DB)
        hours = tracker.stop_timer("E002", now=stop, db_path=TEST_DB)
        self.assertEqual(hours, 0.05)

    def test_monthly_summary(self):
        # E002 = Developer (90 EUR/h), P001 has a budget of 130000 EUR
        tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 10, 5), 2,
                                 db_path=TEST_DB)
        tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 11, 3), 1,
                                 db_path=TEST_DB)
        summary = tracker.get_monthly_summary(db_path=TEST_DB)
        self.assertEqual(len(summary), 2)
        self.assertEqual(summary[0]["month"], "2026-10")
        self.assertEqual(summary[0]["cost"], 180.0)
        self.assertEqual(summary[1]["month"], "2026-11")
        self.assertEqual(summary[1]["cumulative_cost"], 270.0)
        self.assertAlmostEqual(summary[1]["cumulative_share"], 0.2)  # 270 / 130000

    def test_role_summary_with_project_and_month_filter(self):
        # E002 = Developer (90 EUR/h), E001 = Project Manager (120 EUR/h)
        tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 10, 5), 2,
                                 db_path=TEST_DB)
        tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 11, 3), 1,
                                 db_path=TEST_DB)
        tracker.add_manual_entry("E001", "P002", "Planning", date(2026, 11, 3), 1,
                                 db_path=TEST_DB)
        summary = tracker.get_role_summary(project_id="P001", months=["2026-11"],
                                           db_path=TEST_DB)
        self.assertEqual(list(summary), ["Developer"])
        self.assertEqual(summary["Developer"]["hours"], 1)
        self.assertEqual(summary["Developer"]["cost"], 90.0)

    def test_delete_entry(self):
        entry_id = tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 11, 10),
                                            2, db_path=TEST_DB)
        self.assertTrue(tracker.delete_entry(entry_id, TEST_DB))
        self.assertEqual(len(tracker.get_entries_with_costs(db_path=TEST_DB)), 0)

    def test_delete_unknown_entry_returns_false(self):
        self.assertFalse(tracker.delete_entry(999, TEST_DB))

    def test_update_entry_changes_hours_cost_and_end_time(self):
        start = datetime(2026, 11, 10, 9, 0)
        stop = datetime(2026, 11, 10, 10, 0)
        entry_id = tracker.start_timer("E002", "P001", "Codng", now=start, db_path=TEST_DB)
        tracker.stop_timer("E002", now=stop, db_path=TEST_DB)

        tracker.update_entry(entry_id, "P002", "Coding", 2.5, db_path=TEST_DB)
        entry = tracker.get_entries_with_costs(db_path=TEST_DB)[0]
        self.assertEqual(entry["project_id"], "P002")
        self.assertEqual(entry["description"], "Coding")
        self.assertEqual(entry["hours"], 2.5)
        self.assertEqual(entry["cost"], 225.0)  # 2.5 h * 90
        self.assertEqual(entry["end_time"], "2026-11-10 11:30:00")  # 9:00 + 2.5 h

    def test_update_entry_zero_hours_raises(self):
        entry_id = tracker.add_manual_entry("E002", "P001", "Coding", date(2026, 11, 10),
                                            2, db_path=TEST_DB)
        with self.assertRaises(ValueError):
            tracker.update_entry(entry_id, "P001", "Coding", 0, db_path=TEST_DB)

    def test_update_unknown_entry_raises(self):
        with self.assertRaises(ValueError):
            tracker.update_entry(999, "P001", "Coding", 1, db_path=TEST_DB)

    def test_update_customer(self):
        tracker.update_customer("P001", "Muster AG", "Ringstrasse 1", "1010", "Wien",
                                "Austria", db_path=TEST_DB)
        project = database.get_project("P001", TEST_DB)
        self.assertEqual(project["customer"], "Muster AG")
        self.assertEqual(project["customer_street"], "Ringstrasse 1")
        self.assertEqual(project["customer_zip"], "1010")
        self.assertEqual(project["customer_city"], "Wien")
        self.assertEqual(project["customer_country"], "Austria")

    def test_update_customer_empty_name_raises(self):
        with self.assertRaises(ValueError):
            tracker.update_customer("P001", "  ", db_path=TEST_DB)

    def test_old_database_gets_address_columns(self):
        # Database like before: projects table without address columns
        old_db = "test_old_timetracker.db"
        if os.path.exists(old_db):
            os.remove(old_db)
        connection = sqlite3.connect(old_db)
        connection.execute("""CREATE TABLE projects (project_id TEXT PRIMARY KEY,
                              name TEXT NOT NULL, customer TEXT NOT NULL, budget REAL)""")
        connection.execute("INSERT INTO projects VALUES ('P001', 'Webshop', 'Muster GmbH', 1000)")
        connection.commit()
        connection.close()

        database.create_tables(old_db)  # adds the missing columns
        project = database.get_project("P001", old_db)
        os.remove(old_db)
        self.assertEqual(project["customer"], "Muster GmbH")  # old data is still there
        self.assertIn("customer_street", project)
        self.assertEqual(project["customer_street"], None)

    def test_prepare_database_adds_example_data_only_once(self):
        new_db = "test_prepare_timetracker.db"
        if os.path.exists(new_db):
            os.remove(new_db)
        tracker.prepare_database(new_db)
        count = len(tracker.get_entries_with_costs(db_path=new_db))
        tracker.prepare_database(new_db)  # second start: nothing is added
        self.assertTrue(count > 0)
        self.assertEqual(len(tracker.get_entries_with_costs(db_path=new_db)), count)
        os.remove(new_db)

    def test_add_new_entries_only_adds_new_days(self):
        # Old database: example entries only up to OLD_END_DATE, customer with address
        all_entries = seed_data.generate_entries()
        old_entries = [e for e in all_entries if e[3].date() <= seed_data.OLD_END_DATE]
        seed_data.insert_entries(old_entries, TEST_DB)
        database.update_customer("P001", "Muster GmbH", "Mariahilfer Straße 12", "1060",
                                 "Wien", "Austria", TEST_DB)
        connection = sqlite3.connect(TEST_DB)  # old budget of P001
        connection.execute("UPDATE projects SET budget = 95000 WHERE project_id = 'P001'")
        connection.commit()
        connection.close()

        added = seed_data.add_new_entries(TEST_DB)
        self.assertEqual(added, len(all_entries) - len(old_entries))

        connection = sqlite3.connect(TEST_DB)
        count, last = connection.execute(
            "SELECT COUNT(*), MAX(start_time) FROM time_entries").fetchone()
        holiday = connection.execute(
            "SELECT COUNT(*) FROM time_entries WHERE start_time LIKE '2026-12-08%'").fetchone()[0]
        connection.close()
        self.assertEqual(count, len(all_entries))
        self.assertTrue(last.startswith("2026-12-14"))
        self.assertEqual(holiday, 0)

        project = database.get_project("P001", TEST_DB)
        self.assertEqual(project["budget"], 130000.0)
        self.assertEqual(project["customer_street"], "Mariahilfer Straße 12")

        # Second call: nothing is added twice
        self.assertEqual(seed_data.add_new_entries(TEST_DB), 0)


if __name__ == "__main__":
    unittest.main()
