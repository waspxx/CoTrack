import json

import pytest

import app as cotrack


@pytest.mark.parametrize("base, value, unit, expected", [
    ("2025-01-31", 1, "months", "2025-02-28"),
    ("2024-01-31", 1, "months", "2024-02-29"),
    ("2025-11-30", 3, "months", "2026-02-28"),
    ("2025-12-15", 12, "months", "2026-12-15"),
    ("2024-02-29", 1, "years", "2025-02-28"),
    ("2024-02-29", 4, "years", "2028-02-29"),
    ("2025-12-31", 1, "days", "2026-01-01"),
    ("2025-01-31T10:00:00", "1", "months", "2025-02-28"),
    ("2025-01-31 10:00:00", 1, "weeks", None),
    ("non-una-data", 1, "days", None),
    ("", 1, "days", None),
    ("2025-01-31", 0, "days", None),
])
def test_next_target_date(base, value, unit, expected):
    assert cotrack.calculate_next_target_date(base, value, unit) == expected


@pytest.fixture
def vehicle(db):
    db.execute("INSERT INTO users (id, username, password_hash) VALUES (1, 'a@example.com', 'x')")
    db.execute("INSERT INTO garages (id, user_id, name) VALUES (1, 1, 'Casa')")
    db.execute("INSERT INTO vehicles (id, brand, model, type, garage_id) VALUES ('v1', 'Skoda', 'Fabia', 'car', 1)")
    return "v1"


def add_reminder(db, vehicle, description="Tagliando", recurring=1):
    db.execute(
        "INSERT INTO vehicle_activities (id, vehicleId, type, date, description, triggerType, targetDate, targetOdometer,"
        " isRecurring, recurrenceVal, recurrenceUnit, recurrenceKm)"
        " VALUES ('r1', ?, 'reminder', '2024-01-01', ?, 'both', '2024-01-01', 10000, ?, 1, 'years', 15000)",
        (vehicle, description, recurring))


@pytest.mark.parametrize("activity", [
    {"type": "service", "description": json.dumps({"Tagliando": 100})},
    {"type": "service", "category": "TAGLIANDO"},
    {"type": "expense", "description": "tagliando"},
])
def test_matching_activity_renews_recurring_reminder(db, vehicle, activity):
    add_reminder(db, vehicle)
    updated = cotrack.check_and_handle_triggered_reminders(
        db, vehicle, {**activity, "date": "2025-03-10 09:00:00", "odometer": 20000})
    assert [(r["targetDate"], r["nextTargetDate"], r["targetOdometer"]) for r in updated] == [
        ("2025-03-10", "2026-03-10", 35000)]


@pytest.mark.parametrize("recurring, activity", [
    (0, {"type": "service", "description": "Tagliando"}),
    (1, {"type": "service", "description": "Freni"}),
    (1, {"type": "refuel", "description": "Tagliando"}),
])
def test_unrelated_activities_leave_reminder_unchanged(db, vehicle, recurring, activity):
    add_reminder(db, vehicle, recurring=recurring)
    assert cotrack.check_and_handle_triggered_reminders(db, vehicle, {**activity, "date": "2025-03-10"}) == []
    assert db.execute("SELECT targetOdometer FROM vehicle_activities").fetchone()[0] == 10000


def test_new_tires_create_then_refresh_a_single_rotation_reminder(db, vehicle):
    activity = {"type": "service", "description": json.dumps({"Nuovi pneumatici": 400}), "date": "2025-03-10"}
    created = cotrack.ensure_tire_rotation_reminder(db, vehicle, {**activity, "odometer": 20000})
    refreshed = cotrack.ensure_tire_rotation_reminder(db, vehicle, activity, vehicle_odometer=45000)
    assert created["targetOdometer"] == 30000
    assert (refreshed["id"], refreshed["targetOdometer"]) == (created["id"], 55000)
    assert db.execute("SELECT COUNT(*) FROM vehicle_activities").fetchone()[0] == 1


def test_other_services_do_not_create_rotation_reminder(db, vehicle):
    activity = {"type": "service", "description": json.dumps({"Freni": 1}), "date": "2025-03-10", "odometer": 1}
    assert cotrack.ensure_tire_rotation_reminder(db, vehicle, activity) is None
