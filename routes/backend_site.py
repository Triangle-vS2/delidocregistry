from flask import (Blueprint, request, redirect, render_template, url_for,
                   flash, jsonify)
from markupsafe import escape
import logging
from final_project import (get_account, get_historical_data, save_symbol_csv,
                           create_csvs_for_symbols, compute_strategy_profit,
                           sma_cs, mean_reversion_strategy, momentum_strategy,
                           compare_all_strategies_for_all_symbols)
from delivery_app import DatabaseManager
from helpers.db import build_summary, build_portfolio_summary

backend_site = Blueprint('backend_site', __name__)
logger = logging.getLogger(__name__)
db = DatabaseManager()


# ---------- Schema ----------
def create_zones_table():
    with db.get_cursor() as cursor:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS zones (
            id SERIAL PRIMARY KEY,
            name VARCHAR(255) NOT NULL UNIQUE
        );""")


def create_inventory_items_table():
    with db.get_cursor() as cursor:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS inventory_items (
            id SERIAL PRIMARY KEY,
            name VARCHAR(255),
            count INT DEFAULT 1,
            zone_id INT REFERENCES zones(id),
            category VARCHAR(64),
            value_level VARCHAR(16),
            sku VARCHAR(64)
        );""")


def create_price_table():
    with db.get_cursor() as cursor:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS item_prices (
            id SERIAL PRIMARY KEY,
            item_id INT REFERENCES inventory_items(id),
            price NUMERIC(10, 2) NOT NULL
        );""")


def create_invoice_table():
    with db.get_cursor() as cursor:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS invoices (
            id SERIAL PRIMARY KEY,
            invoice_number VARCHAR(255) NOT NULL UNIQUE,
            date DATE NOT NULL,
            total NUMERIC(10, 2) NOT NULL
        );""")


def create_parts_table():
    with db.get_cursor() as cursor:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS parts (
            id SERIAL PRIMARY KEY,
            part_number VARCHAR(255) NOT NULL UNIQUE,
            description VARCHAR(255),
            price NUMERIC(10, 2) NOT NULL
        );""")


def create_invoice_line_table():
    with db.get_cursor() as cursor:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS invoice_line (
            id SERIAL PRIMARY KEY,
            invoice_id INT REFERENCES invoices(id),
            part_id INT REFERENCES parts(id),
            quantity INT NOT NULL
        );""")


# ---------- Queries ----------
def verify_supply(order_id):
    """Returns the order row only if inventory can cover the quantity."""
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT o.id AS order_id, o.item, o.quantity, i.count AS in_stock
            FROM orders o
            JOIN inventory_items i ON LOWER(o.item) = LOWER(i.name)
            WHERE o.id = %s AND i.count >= o.quantity
        """, (int(order_id),))
        return cur.fetchall()


def get_item_by_id(item_id):
    with db.get_cursor() as cursor:
        cursor.execute("""
            SELECT i.id, i.sku, i.name, i.count, z.name AS zone
            FROM inventory_items i
            LEFT JOIN zones z ON i.zone_id = z.id
            WHERE i.id = %s
        """, (item_id,))
        return cursor.fetchone()


def get_zone_id(zone_name: str) -> int:
    with db.get_cursor() as cur:
        cur.execute("""
            INSERT INTO zones (name) VALUES (%s)
            ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name
            RETURNING id
        """, (zone_name,))
        return cur.fetchone()["id"]


def sql_join():
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT i.id, i.sku, i.name, i.count, z.name AS zone
            FROM inventory_items i
            JOIN zones z ON i.zone_id = z.id
            ORDER BY z.name, i.name
        """)
        rows = cur.fetchall()
    inventory = {}
    for r in rows:
        inventory.setdefault(r["zone"], []).append(r)
    return inventory


def get_inventory_by_zone():
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT i.id, i.sku, i.name, i.count, i.zone_id,
                   z.name AS zone, ip.price AS price
            FROM inventory_items i
            JOIN zones z ON i.zone_id = z.id
            LEFT JOIN item_prices ip ON i.id = ip.item_id
            ORDER BY z.name, i.name
        """)
        rows = cur.fetchall()
    inventory = {}
    for r in rows:
        inventory.setdefault(r["zone"].lower(), []).append(r)
    return inventory


def get_inventory_prices():
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT i.id, i.sku, i.name, i.count, i.zone_id,
                   z.name AS zone, ip.price AS price
            FROM inventory_items i
            JOIN zones z ON i.zone_id = z.id
            JOIN item_prices ip ON i.id = ip.item_id
            ORDER BY ip.price, i.sku
        """)
        rows = cur.fetchall()
    price = {}
    for r in rows:
        price.setdefault(r["zone"].lower(), []).append(r)
    return price


def get_invoice_by_order():
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT o.id AS order_id, o.item, o.account,
                   ii.sku AS sku, ii.name AS item_name, ip.price
            FROM orders o
            JOIN inventory_items ii ON o.item = ii.name
            LEFT JOIN item_prices ip ON ii.id = ip.item_id
            ORDER BY o.id DESC
        """)
        return cur.fetchall()


def get_orders_by_user():
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT o.id AS order_id, o.account
            FROM orders o
            JOIN users u ON o.account = u.username
            ORDER BY o.id DESC
        """)
        rows = cur.fetchall()
    orders = {}
    for r in rows:
        orders.setdefault(r["account"], []).append(r)
    return orders


def get_recent_stock_orders(limit=5):
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT so.symbol, s.strat_name AS strategy, so.profit, so.created_at
            FROM stock_orders so
            JOIN strategies s ON so.strategy = s.strat_id
            ORDER BY so.created_at DESC
            LIMIT %s
        """, (limit,))
        return cur.fetchall()


def get_all_inventory():
    with db.get_cursor() as cur:
        cur.execute("SELECT * FROM inventory_items")
        return cur.fetchall()


def join_planner():
    with db.get_cursor() as cursor:
        cursor.execute("""
            SELECT o.account, o.item, o.quantity, z.name AS zone
            FROM orders o
            JOIN inventory_items i ON o.item = i.name
            LEFT JOIN zones z ON i.zone_id = z.id
            WHERE i.count >= o.quantity
        """)
        return cursor.fetchall()


def add_or_increment_item(sku, zone, category, value_level, item_name):
    zone_id = get_zone_id(zone)
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT id, count FROM inventory_items
            WHERE zone_id = %s AND LOWER(name) = LOWER(%s)
        """, (zone_id, item_name))
        row = cur.fetchone()
        if row:
            new_count = row["count"] + 1
            cur.execute("UPDATE inventory_items SET count = %s WHERE id = %s",
                        (new_count, row["id"]))
            return row["id"], new_count, False

        sku_part_1 = {None: 1100, "consumable": 2200,
                      "nonconsumable": 3300}.get(category, 4400)
        sku_part_2 = {None: 1001, "a": 2002, "b": 3003,
                      "c": 4004}.get(value_level, 5005)
        sku = f"{sku_part_1}{sku_part_2}"

        cur.execute("""
            INSERT INTO inventory_items (name, count, zone_id, category, value_level, sku)
            VALUES (%s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (item_name, 1, zone_id, category, value_level, sku))
        return cur.fetchone()["id"], 1, True


def update_user_invoice(username: str, invoice_number: str):
    with db.get_cursor() as cursor:
        cursor.execute("""
            UPDATE invoices
            SET invoice_number = %s
            WHERE invoice_number = (
                SELECT invoice_id FROM users WHERE username = %s
            )
        """, (invoice_number, username))
        return cursor.rowcount


def delete_user_invoice(username: str):
    with db.get_cursor() as cursor:
        cursor.execute("""
            DELETE FROM invoices
            WHERE invoice_number = (
                SELECT invoice_id FROM users WHERE username = %s
            )
        """, (username,))
        return cursor.rowcount


def input_item_price(item_id, price):
    with db.get_cursor() as cur:
        cur.execute("""
            INSERT INTO item_prices (item_id, price)
            VALUES (%s, %s) RETURNING id
        """, (item_id, price))
        return cur.fetchone()["id"]


def update_inventory_item(item_id, new_name):
    with db.get_cursor() as cur:
        cur.execute("UPDATE inventory_items SET name = %s WHERE id = %s",
                    (new_name, item_id))
        return cur.rowcount > 0


def delete_inventory_item(item_id):
    with db.get_cursor() as cur:
        cur.execute("DELETE FROM item_prices WHERE item_id = %s", (item_id,))
        cur.execute("DELETE FROM inventory_items WHERE id = %s", (item_id,))
        return cur.rowcount > 0


def search_contacts(query: str):
    like = f"%{query}%"
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT id, CONCAT(first, ' ', last) AS name, email
            FROM contacts_table
            WHERE phone ILIKE %s OR CONCAT(first, ' ', last) ILIKE %s
        """, (like, like))
        return cur.fetchall()


# ---------- Orders ----------
def create_order(account, item, quantity):
    with db.get_cursor() as cursor:
        cursor.execute("""
            INSERT INTO orders (account, item, quantity)
            VALUES (%s, %s, %s) RETURNING id
        """, (account, item, int(quantity)))
        return cursor.fetchone()["id"]


def get_orders():
    with db.get_cursor() as cursor:
        cursor.execute("SELECT * FROM orders")
        return cursor.fetchall()


def update_order(order_id, new_quantity):
    with db.get_cursor() as cursor:
        cursor.execute("UPDATE orders SET quantity = %s WHERE id = %s",
                       (int(new_quantity), int(order_id)))
        return cursor.rowcount


def delete_order(order_id):
    with db.get_cursor() as cursor:
        cursor.execute("DELETE FROM orders WHERE id = %s", (order_id,))
        return cursor.rowcount


# ---------- Routes ----------
@backend_site.route("/verify_supply", methods=["GET", "POST"])
def verification():
    if request.method == 'POST':
        action = request.form.get('action')
        order_id = request.form.get('order_id')
        try:
            if action == 'check':
                if verify_supply(order_id):
                    flash(f"Order {order_id} is valid and can be fulfilled.")
                else:
                    flash(f"Order {order_id} cannot be fulfilled due to insufficient inventory.")
            elif action == 'update':
                username = request.form.get('username')
                invoice_number = request.form.get('invoice_number')
                update_user_invoice(username=username, invoice_number=invoice_number)
                flash(f"Invoice number for user {username} updated to {invoice_number}.")
        except Exception as e:
            logger.error(e)
            flash("Error", "error")

    return render_template(
        "supply_template.html",
        invoice=get_invoice_by_order(),
        user_orders=get_orders_by_user(),
        orders_items=get_inventory_by_zone(),
        inventory_items=get_all_inventory())


@backend_site.route('/place_order', methods=['GET', 'POST'])
def place_order():
    if request.method == 'POST':
        action = request.form.get('action')
        account = request.form.get('account')
        item = request.form.get('item')
        quantity = request.form.get('quantity')
        try:
            if action == 'create':
                create_order(account, item, quantity)
                flash("order added", "success")
            elif action == 'update':
                update_order(request.form.get('order_id'), quantity)
                flash("updated", "success")
        except Exception as e:
            logger.error(e)
            flash("Error creating order.", "error")
    return render_template("order_placement_template.html",
                           orders=get_invoice_by_order())


@backend_site.after_request
def add_custom_header(response):
    response.headers["X-Inventory-App-backend"] = "test-lab"
    return response


@backend_site.route('/scanner', methods=['GET', 'POST'])
def scanner():
    create_zones_table()
    create_inventory_items_table()
    create_price_table()
    create_invoice_table()
    create_parts_table()
    create_invoice_line_table()
    if request.method == 'POST':
        action = request.form.get('action')
        zone = request.form.get('zone')
        item_name = request.form.get('item', '').strip()
        item_id = request.form.get('item_id')
        category = request.form.get('category')
        value = request.form.get('value')
        price = request.form.get('price')
        try:
            if action == 'add':
                new_id, _, _ = add_or_increment_item(
                    sku=None, zone=zone, category=category,
                    value_level=value, item_name=item_name)
                if price:
                    input_item_price(new_id, price)
                flash('added')
            elif action == 'edit':
                update_inventory_item(item_id, item_name)
                flash('edited')
            elif action == 'delete':
                delete_inventory_item(item_id)
                flash('deleted')
        except Exception as e:
            logger.error(e)
            flash("Error", "error")
        return redirect(url_for('backend_site.scanner'))

    inventory = get_inventory_by_zone()
    return render_template('scanner_template.html',
                           inventory=inventory,
                           price=get_inventory_prices(),
                           summary=build_summary(inventory))


@backend_site.route('/api/zone/<zone_name>', methods=['GET'])
def api_get_zone(zone_name):
    inventory = get_inventory_by_zone()
    zone_name = zone_name.lower()
    if zone_name not in inventory:
        return jsonify(error="zone not found"), 404
    items = inventory[zone_name]
    return jsonify(zone=zone_name, count=len(items), items=items)


@backend_site.route('/api/zone/<int:item_id>', methods=['GET'])
def get_item(item_id):
    item = get_item_by_id(item_id)
    if item is None:
        return jsonify(error="item not found"), 404
    return jsonify(item)


@backend_site.route('/api', methods=['GET'])
def api():
    return render_template('api_template.html', inventory=get_inventory_by_zone())


@backend_site.route('/zone', methods=['GET', 'POST'])
def zone():
    if request.method == 'POST':
        action = request.form.get('action')
        category = request.form.get('category', '')
        abc_value = request.form.get('value', '').strip()
        zone_name = request.form.get('zone', '').strip()
        item = request.form.get('item', '').strip()

        if action == 'add' and zone_name in ['freezer', 'fridge', 'dry', 'other'] and item:
            try:
                _, _, created = add_or_increment_item(
                    sku=None, zone=zone_name, category=category,
                    value_level=abc_value, item_name=item)
                if created:
                    flash(f"created {item}")
            except Exception:
                logger.exception("add failed")
        elif action == 'edit':
            try:
                if update_inventory_item(request.form.get('item_id'), item):
                    flash("updated")
            except Exception:
                logger.exception("edit failed")
        elif action == 'delete':
            try:
                if delete_inventory_item(request.form.get('item_id')):
                    flash('deleted')
            except Exception:
                logger.exception("delete failed")

    inventory = get_inventory_by_zone()
    zones_html = ""
    for zname, items in inventory.items():
        items_html = "".join(
            f"<tr><td>{escape(i['name'])} <strong style='color:#4caf50'>(x{i['count']})</strong> "
            f"<br><b><small>SKU: {escape(i.get('sku') or 'N/A')}</small></b></td>"
            f"<td><mark><input value=\"{escape(i['name'])}\" style=\"width:120px;padding:4px;\" "
            f"onchange=\"updateItem('{escape(zname)}', '{i['id']}', this.value)\"></mark></td>"
            f"<td><button onclick=\"deleteItem('{escape(zname)}', '{i['id']}')\" "
            f"style=\"padding:4px 8px;background:#f44336;color:white;border:none;border-radius:3px;\">🗑️</button></td></tr>"
            for i in items
        ) or "<tr><td colspan='3' style='padding:20px;color:#444;'>Empty</td></tr>"

        zones_html += f"""
        <div style="margin-bottom:30px;">
            <h3 style="color:#2196f3;">🧊 {escape(zname.title())}</h3>
            <table style="width:100%;border-collapse:collapse;margin-bottom:15px;">
                <thead><tr style="background:#f5f5f5;">
                    <th style="padding:10px;border:1px solid #ddd;">Item description; part #101 or SKU</th>
                    <th style="padding:10px;border:1px solid #ddd;">Edit</th>
                    <th style="padding:10px;border:1px solid #ddd;">Action</th>
                </tr></thead>
                <tbody>{items_html}</tbody>
            </table>
        </div>"""

    zones_display = "".join(
        f"<div><strong>{escape(k.title())}:</strong> "
        f"{escape(', '.join(i['name'] for i in v) or 'Empty')}</div>"
        for k, v in inventory.items()
    )
    return render_template('zone_template.html',
                           zones_html=zones_html,
                           zones_display=zones_display,
                           inventory=inventory)


@backend_site.route('/search')
def search():
    query = request.args.get('q', '').strip()
    results = []
    if query:
        try:
            results = search_contacts(query)
        except Exception:
            logger.exception("search failed")
    return render_template('search.html', results=results, query=query)


@backend_site.route('/time_frame', methods=['GET', 'POST'])
def time_frame():
    if request.method == 'POST':
        try:
            prod = request.form.get('prod', '').strip()
            stock_order = int(request.form.get('stock_order', 0))
            variance = int(request.form.get('variance', 0))
            season = request.form.get('season', 'winter')
            # add_stock_order() is not defined anywhere in your code yet
            # _, order_qty = add_stock_order(prod, stock_order, variance, season)
        except ValueError:
            flash("enter valid numbers")
        except Exception:
            logger.exception("time_frame failed")

    recent_orders = get_recent_stock_orders(limit=5)
    orders_html = "".join(
        f"<div style='padding: 8px; border-bottom: 1px solid #eee;'>"
        f"{escape(d['symbol'])}: <strong>{d['profit']}</strong> "
        f"({escape(d['strategy'])}) - {d['created_at']}</div>"
        for d in recent_orders
    ) or "<p>No orders yet</p>"
    return render_template('time_frame_template.html', orders_html=orders_html)
