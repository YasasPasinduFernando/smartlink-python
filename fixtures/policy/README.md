# Language-independent policy fixtures

JSON scenarios consumed by Python tests now and by a future Rust port.

Each file defines:

- `settings` — switching/monitoring thresholds
- `profiles` — networks with category/priority/active flags
- `measurements` — per-id capacity samples
- `engine` — optional paused/locked/cooldown state
- `expect` — required decision action/target/reason

Run Python: `pytest tests/unit/test_policy_fixtures.py`
