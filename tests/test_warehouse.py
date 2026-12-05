"""Unit tests for the Warehouse Management System service layer
(warehouse.py).

Run from the project folder with:

    pip install -r requirements-dev.txt
    pytest

Tests use a temporary data file (``warehouse.DATA_FILE`` is pointed
at ``tmp_path``), so they never touch the real ``warehouse.json``.
"""

from __future__ import annotations

import json

import pytest

import warehouse


@pytest.fixture(autouse=True)
def isolated_data_file(tmp_path, monkeypatch):
    """Point the service at a fresh temporary data file per test."""
    monkeypatch.setattr(warehouse, "DATA_FILE",
                        str(tmp_path / "warehouse.json"))


def _location(code="A-01"):
    """Add a standard location and return it."""
    return warehouse.add_location(code, f"Shelf {code}")


def _item(sku="BOLT-M8", quantity=100):
    """Add a standard item at location 1 and return it."""
    return warehouse.add_item(sku, "Steel bolt M8", 1, quantity=quantity,
                              reorder_level=20,
                              unit_price_cents=warehouse.parse_money("15.50"))


def test_add_location_requires_code_and_name():
    """Locations need a unique code and a name."""
    loc = warehouse.add_location("A-01", "Shelf A row 1", capacity=500)
    assert loc["id"] == 1
    assert loc["capacity"] == 500
    with pytest.raises(warehouse.WarehouseError, match="already exists"):
        warehouse.add_location("a-01", "Another shelf")
    with pytest.raises(warehouse.WarehouseError, match="code is required"):
        warehouse.add_location("   ", "Shelf")
    with pytest.raises(warehouse.WarehouseError, match="Capacity"):
        warehouse.add_location("A-02", "Shelf", capacity=0)


def test_add_item_defaults_and_opening_stock_movement():
    """An item stores its SKU, reorder level and price; opening stock
    is recorded as an incoming movement."""
    _location()
    item = _item()
    assert item["id"] == 1
    assert item["quantity"] == 100
    assert item["unit_price_cents"] == 1550
    movements = warehouse.list_movements(item_id=1)
    assert len(movements) == 1
    assert movements[0]["type"] == "in"
    assert movements[0]["quantity"] == 100


def test_add_item_rejects_bad_input():
    """Duplicate SKUs, missing locations and negative values fail."""
    _location()
    _item()
    with pytest.raises(warehouse.WarehouseError, match="already exists"):
        warehouse.add_item("bolt-m8", "Another bolt", 1)
    with pytest.raises(warehouse.WarehouseError, match="No location"):
        warehouse.add_item("NUT-M8", "Nut", 9)
    with pytest.raises(warehouse.WarehouseError, match="cannot be negative"):
        warehouse.add_item("NUT-M8", "Nut", 1, quantity=-1)
    with pytest.raises(warehouse.WarehouseError, match="SKU is required"):
        warehouse.add_item("   ", "Nut", 1)


def test_stock_in_and_out_change_quantity():
    """Stock in adds, stock out subtracts, and both are recorded."""
    _location()
    _item(quantity=100)
    warehouse.stock_in(1, 50, "Supplier delivery")
    assert warehouse.list_items()[0]["quantity"] == 150
    warehouse.stock_out(1, 30, "Order #1042")
    assert warehouse.list_items()[0]["quantity"] == 120
    movements = warehouse.list_movements(item_id=1)
    assert [m["type"] for m in movements] == ["out", "in", "in"]
    assert movements[0]["note"] == "Order #1042"


def test_stock_out_refuses_insufficient_stock():
    """Issuing more than is on hand fails and changes nothing."""
    _location()
    _item(quantity=10)
    with pytest.raises(warehouse.WarehouseError, match="Not enough stock"):
        warehouse.stock_out(1, 11)
    assert warehouse.list_items()[0]["quantity"] == 10
    # Issuing exactly what is on hand is fine.
    warehouse.stock_out(1, 10)
    assert warehouse.list_items()[0]["quantity"] == 0


def test_stock_movements_reject_bad_quantities_and_missing_items():
    """Zero/negative quantities and missing items are refused."""
    _location()
    _item()
    with pytest.raises(warehouse.WarehouseError, match="positive whole"):
        warehouse.stock_in(1, 0)
    with pytest.raises(warehouse.WarehouseError, match="positive whole"):
        warehouse.stock_out(1, -5)
    with pytest.raises(warehouse.WarehouseError, match="No item"):
        warehouse.stock_in(9, 5)
    with pytest.raises(warehouse.WarehouseError, match="No item"):
        warehouse.list_movements(item_id=9)


def test_low_stock_detection():
    """Items at or below their reorder level are flagged low."""
    _location()
    _item("BOLT-M8", quantity=100)
    warehouse.add_item("PAINT", "White paint", 1, quantity=8,
                       reorder_level=10)
    low = warehouse.low_stock_items()
    assert [i["sku"] for i in low] == ["PAINT"]
    assert low[0]["low"] is True
    warehouse.stock_out(1, 80)  # 100 -> 20, exactly at reorder level
    assert [i["sku"] for i in warehouse.low_stock_items()] == \
        ["BOLT-M8", "PAINT"]


def test_list_items_enriches_location_and_value():
    """Listings fill in the location code and formatted money."""
    _location()
    _item()
    row = warehouse.list_items()[0]
    assert row["location"] == "A-01"
    assert row["unit_price"] == "Rs 15.50"
    assert row["value"] == "Rs 1,550.00"
    assert row["low"] is False


def test_stats_counts_units_and_value():
    """Stats count locations/items/movements and value the stock."""
    _location()
    _item(quantity=100)
    warehouse.stock_in(1, 50)
    stats = warehouse.stats()
    assert stats["locations"] == 1
    assert stats["items"] == 1
    assert stats["total_units"] == 150
    assert stats["low_stock"] == 0
    assert stats["movements"] == 2
    assert stats["value_cents"] == 150 * 1550
    assert stats["value_total"] == "Rs 2,325.00"


def test_load_data_survives_corrupted_file(tmp_path, monkeypatch):
    """A corrupted warehouse.json starts empty instead of crashing."""
    bad_file = tmp_path / "warehouse.json"
    bad_file.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(warehouse, "DATA_FILE", str(bad_file))
    assert warehouse.load_data() == warehouse.empty_store()
    assert warehouse.list_items() == []


def test_save_and_load_round_trip():
    """Saved items load back exactly."""
    _location()
    _item()
    stored = json.loads(open(warehouse.DATA_FILE, encoding="utf-8").read())
    assert stored["items"][0]["sku"] == "BOLT-M8"
    assert warehouse.list_items()[0]["sku"] == "BOLT-M8"
