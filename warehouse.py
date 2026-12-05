#!/usr/bin/env python3
"""Warehouse Management System — storage locations, incoming goods,
outgoing goods and inventory levels.

Architecture
------------
This module is the **service layer**: pure functions that own the data
and the rules (``load_data`` / ``save_data`` plus ``add_location``,
``add_item``, ``stock_in``, ``stock_out`` and friends). They raise
:class:`WarehouseError` on bad input or a missing record instead of
printing or exiting, so the command-line app and the Flask web app
(``app.py``) can both use them.

The ``cmd_*`` functions at the bottom are the thin command-line
wrappers: they turn parsed arguments into service calls and print the
results. ``app.py`` does the same for HTTP requests.

Every stock change is recorded as a movement (``in`` or ``out``), so
the inventory level is always the sum of the movements and the
history is auditable. Prices are integer cents (never floats).

Data is stored in ``warehouse.json`` next to this file.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date
from decimal import Decimal, InvalidOperation

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "warehouse.json")

MOVEMENT_TYPES = ("in", "out")


class WarehouseError(ValueError):
    """Raised when a warehouse operation is invalid (bad input, missing record)."""


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def empty_store() -> dict:
    """Return a fresh, empty data store."""
    return {"locations": [], "items": [], "movements": []}


def load_data() -> dict:
    """Load the store from :data:`DATA_FILE`.

    Returns an empty store when the file does not exist yet, and also
    when it is corrupted (a warning is printed to stderr in that case).
    """
    if not os.path.exists(DATA_FILE):
        return empty_store()
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            print(f"Warning: {DATA_FILE} is corrupted; starting with an "
                  "empty store.", file=sys.stderr)
            return empty_store()
    if not isinstance(data, dict):
        return empty_store()
    store = empty_store()
    store.update({k: v for k, v in data.items() if k in store
                  and isinstance(v, list)})
    return store


def save_data(data: dict) -> None:
    """Persist ``data`` to :data:`DATA_FILE` as indented JSON."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Pure helpers (no I/O)
# ---------------------------------------------------------------------------

def parse_money(value: str) -> int:
    """Parse a money amount like ``"250.00"`` into integer cents.

    Uses :class:`decimal.Decimal`, never floats. Raises
    :class:`WarehouseError` on bad input, negative amounts, or more
    than two decimal places.
    """
    try:
        amount = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        raise WarehouseError(f"invalid amount {value!r}: expected a number "
                             "like 250.00")
    if amount < 0:
        raise WarehouseError("Amount cannot be negative.")
    if -amount.as_tuple().exponent > 2:
        raise WarehouseError(f"invalid amount {value!r}: at most two "
                             "decimal places allowed")
    return int(amount * 100)


def format_money(cents: int) -> str:
    """Format integer ``cents`` as e.g. ``"Rs 250.00"``."""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}Rs {cents // 100:,}.{cents % 100:02d}"


def next_id(items: list[dict]) -> int:
    """Return the next free id for a list of records."""
    return max((r["id"] for r in items), default=0) + 1


def find(items: list[dict], record_id: int) -> dict | None:
    """Return the record with ``record_id``, or ``None`` when missing."""
    for record in items:
        if record["id"] == record_id:
            return record
    return None


def location_name(data: dict, location_id: int) -> str:
    """Return a location's code, or ``"#<id>"`` when it is gone."""
    location = find(data["locations"], location_id)
    return location["code"] if location else f"#{location_id}"


# ---------------------------------------------------------------------------
# Service operations
# ---------------------------------------------------------------------------

def add_location(code: str, name: str, capacity: int | None = None) -> dict:
    """Add a storage location, persist it and return it.

    Raises :class:`WarehouseError` on a blank/duplicate code, a blank
    name, or a non-positive capacity.
    """
    code, name = code.strip(), name.strip()
    if not code:
        raise WarehouseError("Location code is required.")
    if not name:
        raise WarehouseError("Location name is required.")
    if capacity is not None and (not isinstance(capacity, int)
                                 or isinstance(capacity, bool)
                                 or capacity <= 0):
        raise WarehouseError("Capacity must be a positive whole number.")
    data = load_data()
    if any(loc["code"].lower() == code.lower() for loc in data["locations"]):
        raise WarehouseError(f"Location {code!r} already exists.")
    location = {
        "id": next_id(data["locations"]),
        "code": code,
        "name": name,
        "capacity": capacity,
    }
    data["locations"].append(location)
    save_data(data)
    return location


def add_item(sku: str, name: str, location_id: int,
             quantity: int = 0, reorder_level: int = 5,
             unit_price_cents: int = 0, unit: str = "pcs") -> dict:
    """Add an inventory item, persist it and return it.

    Raises :class:`WarehouseError` on a blank/duplicate SKU, a blank
    name, a missing location, or negative quantities/prices. An
    opening quantity above zero is recorded as an ``in`` movement.
    """
    sku, name, unit = sku.strip(), name.strip(), unit.strip() or "pcs"
    if not sku:
        raise WarehouseError("SKU is required.")
    if not name:
        raise WarehouseError("Item name is required.")
    if quantity is None:
        quantity = 0
    if reorder_level is None:
        reorder_level = 5
    for label, value in (("quantity", quantity),
                         ("reorder level", reorder_level),
                         ("unit price", unit_price_cents)):
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise WarehouseError(f"{label.capitalize()} cannot be negative.")
    data = load_data()
    if any(i["sku"].lower() == sku.lower() for i in data["items"]):
        raise WarehouseError(f"Item with SKU {sku!r} already exists.")
    if find(data["locations"], location_id) is None:
        raise WarehouseError(f"No location with id {location_id}.")
    item = {
        "id": next_id(data["items"]),
        "sku": sku,
        "name": name,
        "location_id": location_id,
        "quantity": quantity,
        "reorder_level": reorder_level,
        "unit_price_cents": unit_price_cents,
        "unit": unit,
    }
    data["items"].append(item)
    if quantity > 0:
        data["movements"].append({
            "id": next_id(data["movements"]),
            "item_id": item["id"],
            "type": "in",
            "quantity": quantity,
            "note": "Opening stock",
            "date": date.today().isoformat(),
        })
    save_data(data)
    return item


def _get_item(data: dict, item_id: int) -> dict:
    """Return the item or raise :class:`WarehouseError`."""
    item = find(data["items"], item_id)
    if item is None:
        raise WarehouseError(f"No item with id {item_id}.")
    return item


def _move(data: dict, item: dict, kind: str, quantity: int,
          note: str) -> dict:
    """Apply a stock movement to ``item`` and return it (no save)."""
    if kind == "out" and quantity > item["quantity"]:
        raise WarehouseError(
            f"Not enough stock: {item['name']} has "
            f"{item['quantity']} {item['unit']} on hand, tried to remove "
            f"{quantity}.")
    item["quantity"] += quantity if kind == "in" else -quantity
    movement = {
        "id": next_id(data["movements"]),
        "item_id": item["id"],
        "type": kind,
        "quantity": quantity,
        "note": note.strip(),
        "date": date.today().isoformat(),
    }
    data["movements"].append(movement)
    return movement


def stock_in(item_id: int, quantity: int, note: str = "") -> dict:
    """Record incoming goods and return the movement.

    Raises :class:`WarehouseError` on a missing item or a quantity
    that is not a positive whole number.
    """
    if not isinstance(quantity, int) or isinstance(quantity, bool) \
            or quantity <= 0:
        raise WarehouseError("Quantity must be a positive whole number.")
    data = load_data()
    movement = _move(data, _get_item(data, item_id), "in", quantity, note)
    save_data(data)
    return movement


def stock_out(item_id: int, quantity: int, note: str = "") -> dict:
    """Record outgoing goods and return the movement.

    Raises :class:`WarehouseError` on a missing item, a non-positive
    quantity, or insufficient stock.
    """
    if not isinstance(quantity, int) or isinstance(quantity, bool) \
            or quantity <= 0:
        raise WarehouseError("Quantity must be a positive whole number.")
    data = load_data()
    movement = _move(data, _get_item(data, item_id), "out", quantity, note)
    save_data(data)
    return movement


def list_locations() -> list[dict]:
    """Return all locations, each with its stored item count."""
    data = load_data()
    return [{**loc,
             "items": sum(1 for i in data["items"]
                          if i["location_id"] == loc["id"]),
             "units": sum(i["quantity"] for i in data["items"]
                          if i["location_id"] == loc["id"])}
            for loc in data["locations"]]


def list_items(location_id: int | None = None,
               low_stock_only: bool = False) -> list[dict]:
    """Return items (optionally filtered by location or low stock),
    each with its location code, a ``low`` flag and a formatted
    ``unit_price`` string."""
    data = load_data()
    rows = data["items"]
    if location_id is not None:
        rows = [i for i in rows if i["location_id"] == location_id]
    if low_stock_only:
        rows = [i for i in rows if i["quantity"] <= i["reorder_level"]]
    return [{**i,
             "location": location_name(data, i["location_id"]),
             "low": i["quantity"] <= i["reorder_level"],
             "unit_price": format_money(i["unit_price_cents"]),
             "value": format_money(i["quantity"] * i["unit_price_cents"])}
            for i in rows]


def low_stock_items() -> list[dict]:
    """Return items at or below their reorder level."""
    return list_items(low_stock_only=True)


def list_movements(item_id: int | None = None) -> list[dict]:
    """Return movements (optionally for one item), newest first, each
    with the item name filled in."""
    data = load_data()
    rows = data["movements"]
    if item_id is not None:
        if find(data["items"], item_id) is None:
            raise WarehouseError(f"No item with id {item_id}.")
        rows = [m for m in rows if m["item_id"] == item_id]
    out = []
    for m in sorted(rows, key=lambda r: r["id"], reverse=True):
        item = find(data["items"], m["item_id"])
        out.append({**m, "item_name": item["name"] if item else
                    f"#{m['item_id']}"})
    return out


def stats() -> dict:
    """Return dashboard counts, total units, low-stock count and the
    total inventory value (integer cents and formatted)."""
    data = load_data()
    value = sum(i["quantity"] * i["unit_price_cents"]
                for i in data["items"])
    return {
        "locations": len(data["locations"]),
        "items": len(data["items"]),
        "total_units": sum(i["quantity"] for i in data["items"]),
        "low_stock": sum(1 for i in data["items"]
                         if i["quantity"] <= i["reorder_level"]),
        "movements": len(data["movements"]),
        "value_cents": value,
        "value_total": format_money(value),
    }


# ---------------------------------------------------------------------------
# Command-line wrappers (thin: arguments -> service -> printed output)
# ---------------------------------------------------------------------------

def _err(exc: WarehouseError) -> int:
    """Print a service error to stderr and return exit code 1."""
    print(f"Error: {exc}", file=sys.stderr)
    return 1


def cmd_location_add(args: argparse.Namespace) -> int:
    """Add a location from parsed CLI arguments."""
    try:
        loc = add_location(args.code, args.name, args.capacity)
    except WarehouseError as exc:
        return _err(exc)
    print(f"Added location [{loc['id']}] {loc['code']} — {loc['name']}"
          + (f" (capacity {loc['capacity']})" if loc["capacity"] else ""))
    return 0


def cmd_item_add(args: argparse.Namespace) -> int:
    """Add an item from parsed CLI arguments."""
    try:
        item = add_item(args.sku, args.name, args.location_id,
                        args.quantity, args.reorder_level,
                        parse_money(args.price), args.unit)
    except WarehouseError as exc:
        return _err(exc)
    print(f"Added item [{item['id']}] {item['sku']} — {item['name']} "
          f"({item['quantity']} {item['unit']} at location "
          f"{item['location_id']}).")
    return 0


def cmd_stock_in(args: argparse.Namespace) -> int:
    """Record incoming goods from parsed CLI arguments."""
    try:
        movement = stock_in(args.id, args.quantity, args.note)
    except WarehouseError as exc:
        return _err(exc)
    print(f"Received {movement['quantity']} unit(s) of item [{args.id}].")
    return 0


def cmd_stock_out(args: argparse.Namespace) -> int:
    """Record outgoing goods from parsed CLI arguments."""
    try:
        movement = stock_out(args.id, args.quantity, args.note)
    except WarehouseError as exc:
        return _err(exc)
    print(f"Issued {movement['quantity']} unit(s) of item [{args.id}].")
    return 0


def cmd_list_items(args: argparse.Namespace) -> int:
    """List items from parsed CLI arguments."""
    items = list_items(args.location_id, args.low_stock)
    if not items:
        print("No items found.")
        return 0
    for i in items:
        flag = " — LOW STOCK" if i["low"] else ""
        print(f"[{i['id']}] {i['sku']} — {i['name']}: {i['quantity']} "
              f"{i['unit']} at {i['location']} "
              f"(reorder at {i['reorder_level']}){flag}")
    return 0


def cmd_list_locations(args: argparse.Namespace) -> int:
    """List locations from parsed CLI arguments."""
    locations = list_locations()
    if not locations:
        print("No locations yet.")
        return 0
    for loc in locations:
        print(f"[{loc['id']}] {loc['code']} — {loc['name']}: "
              f"{loc['items']} item(s), {loc['units']} unit(s)"
              + (f", capacity {loc['capacity']}" if loc["capacity"] else ""))
    return 0


def cmd_list_movements(args: argparse.Namespace) -> int:
    """List movements from parsed CLI arguments."""
    try:
        rows = list_movements(args.item_id)
    except WarehouseError as exc:
        return _err(exc)
    if not rows:
        print("No movements found.")
        return 0
    for m in rows:
        print(f"[{m['id']}] {m['date']} {m['type'].upper()} "
              f"{m['quantity']} x {m['item_name']}"
              + (f" — {m['note']}" if m["note"] else ""))
    return 0


def cmd_low_stock(args: argparse.Namespace) -> int:
    """Show low-stock items from parsed CLI arguments."""
    items = low_stock_items()
    if not items:
        print("No low-stock items. 🎉")
        return 0
    for i in items:
        print(f"[{i['id']}] {i['sku']} — {i['name']}: {i['quantity']} "
              f"{i['unit']} left (reorder at {i['reorder_level']})")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    """Show dashboard statistics from parsed CLI arguments."""
    s = stats()
    print(f"Locations: {s['locations']} | Items: {s['items']} | Total "
          f"units: {s['total_units']} | Low stock: {s['low_stock']} | "
          f"Inventory value: {s['value_total']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="warehouse.py",
        description="Warehouse Management System — locations, incoming "
                    "and outgoing goods, inventory levels.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("location-add", help="Add a storage location.")
    p.add_argument("code", help="Location code, e.g. A-01.")
    p.add_argument("name", help="Location name, e.g. Shelf A row 1.")
    p.add_argument("--capacity", type=int, default=None,
                   help="Capacity in units (optional).")
    p.set_defaults(func=cmd_location_add)

    p = sub.add_parser("item-add", help="Add an inventory item.")
    p.add_argument("sku", help="Stock-keeping unit, e.g. BOLT-M8.")
    p.add_argument("name", help="Item name.")
    p.add_argument("location_id", type=int, help="Location id.")
    p.add_argument("--quantity", type=int, default=0,
                   help="Opening quantity (default: 0).")
    p.add_argument("--reorder-level", type=int, default=5,
                   help="Reorder level (default: 5).")
    p.add_argument("--price", default="0",
                   help="Unit price, e.g. 250.00 (default: 0).")
    p.add_argument("--unit", default="pcs", help="Unit, e.g. pcs (default).")
    p.set_defaults(func=cmd_item_add)

    p = sub.add_parser("stock-in", help="Record incoming goods.")
    p.add_argument("id", type=int, help="Item id.")
    p.add_argument("quantity", type=int, help="Quantity received.")
    p.add_argument("--note", default="", help="Note, e.g. supplier name.")
    p.set_defaults(func=cmd_stock_in)

    p = sub.add_parser("stock-out", help="Record outgoing goods.")
    p.add_argument("id", type=int, help="Item id.")
    p.add_argument("quantity", type=int, help="Quantity issued.")
    p.add_argument("--note", default="", help="Note, e.g. order number.")
    p.set_defaults(func=cmd_stock_out)

    p = sub.add_parser("list-items", help="List items.")
    p.add_argument("--location-id", type=int, default=None,
                   help="Only items at this location.")
    p.add_argument("--low-stock", action="store_true",
                   help="Only low-stock items.")
    p.set_defaults(func=cmd_list_items)

    p = sub.add_parser("list-locations", help="List locations.")
    p.set_defaults(func=cmd_list_locations)

    p = sub.add_parser("list-movements", help="List stock movements.")
    p.add_argument("--item-id", type=int, default=None,
                   help="Only movements for this item.")
    p.set_defaults(func=cmd_list_movements)

    p = sub.add_parser("low-stock", help="Show low-stock items.")
    p.set_defaults(func=cmd_low_stock)

    p = sub.add_parser("stats", help="Show dashboard statistics.")
    p.set_defaults(func=cmd_stats)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for the command-line app."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
