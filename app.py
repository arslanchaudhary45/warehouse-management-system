#!/usr/bin/env python3
"""Warehouse Management System — web UI (Flask).

Thin routes only: each handler parses and validates its HTTP input,
calls one service function from :mod:`warehouse`, then renders a page or
redirects. All rules (validation, ids, sorting, statuses) live in
``warehouse.py``; nothing about the domain is decided here.

Run it with:

    pip install -r requirements.txt
    python app.py

Then open http://127.0.0.1:5000 in your browser.
Set the PORT environment variable to use a different port.
The command-line app still works exactly as before: python3 warehouse.py --help
"""

import os
import sys

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import warehouse as svc

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-key")

APP_NAME = "Warehouse Management System"
APP_TAGLINE = "Track storage locations, incoming goods, outgoing goods and inventory levels"


def _fmt(template: str, result: dict) -> str:
    """Fill ``{key}`` placeholders in ``template`` from ``result``."""
    if not isinstance(result, dict):
        return template
    out = template
    for key, value in result.items():
        out = out.replace("{" + str(key) + "}", str(value))
    return out


def _int_field(value: str | None, label: str) -> int:
    """Parse a required whole-number form field.

    Raises the service error on blank or non-numeric input.
    """
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        raise svc.WarehouseError(f"{label} must be a whole number.")


def _int_field_opt(value: str | None, label: str) -> int | None:
    """Parse an optional whole-number form field; ``None`` when blank."""
    value = (value or "").strip()
    if not value:
        return None
    return _int_field(value, label)


def _int_list_field(value: str | None, label: str) -> list[int]:
    """Parse a comma-separated list of whole numbers."""
    parts = [p.strip() for p in (value or "").split(",") if p.strip()]
    try:
        return [int(p) for p in parts]
    except ValueError:
        raise svc.WarehouseError(f"{label} must be comma-separated whole "
                          "numbers, e.g. 1,2,3.")


def _str_list_field(value: str | None, label: str) -> list[str]:
    """Parse a ``;``-separated list of strings."""
    parts = [p.strip() for p in (value or "").split(";") if p.strip()]
    if not parts:
        raise svc.WarehouseError(f"{label} is required.")
    return parts


@app.context_processor
def inject_globals() -> dict:
    """Make the app name and tagline available to every template."""
    return {"app_name": APP_NAME, "app_tagline": APP_TAGLINE}



@app.route("/")
def index() -> str:
    """Dashboard: stat cards, forms and tables."""
    try:
        stats = svc.stats()
        locations = svc.list_locations()
        items = svc.list_items()
        movements = svc.list_movements()
    except svc.WarehouseError as exc:
        flash(str(exc), "error")
        stats = {}
        locations = []
        items = []
        movements = []
    return render_template("index.html", stats=stats, locations=locations, items=items, movements=movements)



@app.route("/location/add", methods=["POST"])
def location_add() -> str:
    """Add storage location from the dashboard form, then go back."""
    try:
        code = request.form.get("code", "")
        name = request.form.get("name", "")
        capacity = _int_field_opt(request.form.get("capacity", ""), "Capacity (units)")
        result = svc.add_location(code=code, name=name, capacity=capacity)
    except svc.WarehouseError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(_fmt("Added location {code} — {name}.", result), "success")
    return redirect(url_for("index"))



@app.route("/item/add", methods=["POST"])
def item_add() -> str:
    """Add inventory item from the dashboard form, then go back."""
    try:
        sku = request.form.get("sku", "")
        name = request.form.get("name", "")
        location_id = _int_field(request.form.get("location_id", ""), "Location")
        quantity = _int_field_opt(request.form.get("quantity", ""), "Opening quantity")
        reorder_level = _int_field_opt(request.form.get("reorder_level", ""), "Reorder level")
        unit_price_cents = svc.parse_money(request.form.get("unit_price_cents", "") or "0")
        unit = request.form.get("unit", "")
        result = svc.add_item(sku=sku, name=name, location_id=location_id, quantity=quantity, reorder_level=reorder_level, unit_price_cents=unit_price_cents, unit=unit)
    except svc.WarehouseError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(_fmt("Added item {sku} — {name}.", result), "success")
    return redirect(url_for("index"))



@app.route("/stock/in", methods=["POST"])
def stock_in() -> str:
    """Record incoming goods from the dashboard form, then go back."""
    try:
        item_id = _int_field(request.form.get("item_id", ""), "Item")
        quantity = _int_field(request.form.get("quantity", ""), "Quantity received")
        note = request.form.get("note", "")
        result = svc.stock_in(item_id=item_id, quantity=quantity, note=note)
    except svc.WarehouseError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(_fmt("Received {quantity} unit(s).", result), "success")
    return redirect(url_for("index"))



@app.route("/stock/out", methods=["POST"])
def stock_out() -> str:
    """Record outgoing goods from the dashboard form, then go back."""
    try:
        item_id = _int_field(request.form.get("item_id", ""), "Item")
        quantity = _int_field(request.form.get("quantity", ""), "Quantity issued")
        note = request.form.get("note", "")
        result = svc.stock_out(item_id=item_id, quantity=quantity, note=note)
    except svc.WarehouseError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(_fmt("Issued {quantity} unit(s).", result), "success")
    return redirect(url_for("index"))



if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="127.0.0.1", port=port)
