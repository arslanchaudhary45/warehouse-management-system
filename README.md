# Warehouse Management System

Track storage locations, incoming goods, outgoing goods and inventory levels. Add storage locations and items, record goods coming in and going out, and watch low-stock alerts. Every stock change is recorded as a movement, so the history is auditable.

## Web app

```bash
cd warehouse-management-system
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 in your browser. The web app covers everything the CLI does: add locations and items, record stock in/out, browse movements and spot low-stock items. Set the `PORT` environment variable to run on a different port.

## Setup

```bash
cd warehouse-management-system
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Requirements

- Python 3.12+
- Flask (for the web app only; see `requirements.txt`)

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests in `tests/` cover the service layer in `warehouse.py`: location/item creation, stock in/out, insufficient-stock protection, low-stock detection, movement history and validation errors.

## Architecture

- `warehouse.py` — the service layer: rules, validation and storage (typed functions, `WarehouseError` on bad input). The `cmd_*` functions at the bottom are thin command-line wrappers around it.
- `app.py` — the Flask web UI: thin routes that validate HTTP input and call the service. No domain rules live in the routes.
- `templates/` + `static/` — the web pages and the shared design system (same layout, colors and components as the other projects).
- `warehouse.json` — the data file (created on first use; shipped with a small amount of clearly-marked demo data).

## Command line

```bash
cd warehouse-management-system
python3 warehouse.py --help
```

## Commands

```bash
python3 warehouse.py location-add A-01 "Shelf A row 1" --capacity 500
```

```bash
python3 warehouse.py item-add BOLT-M8 "Steel bolt M8" 1 --quantity 100 --reorder-level 20 --price 15.50
```

```bash
python3 warehouse.py stock-in 1 50 --note "Supplier: Lahore Hardware"
```

```bash
python3 warehouse.py stock-out 1 30 --note "Order #1042"
```

```bash
python3 warehouse.py low-stock
```

```bash
python3 warehouse.py list-movements --item-id 1
```

```bash
python3 warehouse.py stats
```

## Data

Locations, items and movements are saved in `warehouse.json` in this folder. Each movement records its type (`in` or `out`), item id, quantity, note and date; an item's on-hand quantity is updated with every movement.
