# Development Guide

## Setup

```bash
git clone https://github.com/YasasPasinduFernando/smartlink-python.git
cd smartlink
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Commands

```bash
pytest
ruff check src tests
ruff format src tests
smartlink --simulate --headless --once
```

## Safety rules

- Never mutate the developer’s live network without explicit approval.
- Prefer `--simulate` and dry-run backends in automation.
- Never commit credentials, Wi-Fi passwords, tokens, personal SSIDs, or local `*.db` files.
- Do not force-push or overwrite unrelated repositories.

## Adding a test network scenario

```python
from smartlink.simulation.engine import demo_scenario
sim = demo_scenario()
sim.set_speed("primary-unlimited", 4.0)
```

## Packaging notes

See `scripts/install.sh` and `packaging/systemd/smartlink.service`.
