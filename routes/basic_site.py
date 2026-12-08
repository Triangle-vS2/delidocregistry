from flask import (Blueprint, request, redirect, render_template,
                   url_for, flash, get_flashed_messages)
from markupsafe import Markup, escape
import random, logging, time
from delivery_app import DatabaseManager

basic_site = Blueprint('basic_site', __name__)
logger = logging.getLogger(__name__)
db = DatabaseManager()


def create_tables():
    """Database itself must already exist (e.g. `createdb delidocdb`)."""
    with db.get_cursor() as cursor:
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id SERIAL PRIMARY KEY,
            account VARCHAR(255) NOT NULL,
            item VARCHAR(255) NOT NULL,
            quantity INT NOT NULL
        );""")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS items (
            id VARCHAR(64) PRIMARY KEY,
            sku VARCHAR(64),
            name VARCHAR(255),
            "count" INT DEFAULT 1,
            zone VARCHAR(32),
            category VARCHAR(64),
            value_code VARCHAR(16)
        );""")
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS contacts_table (
            id VARCHAR(64) PRIMARY KEY,
            first VARCHAR(255),
            last VARCHAR(255),
            email VARCHAR(255),
            phone VARCHAR(64)
        );""")
    # If get_cursor() doesn't auto-commit, call the connection's commit() here.


# ---------- Contacts ----------
def search_contacts(query: str):
    sql = """
    SELECT id, CONCAT(first, ' ', last) AS name, email
    FROM contacts_table
    WHERE phone ILIKE %s OR CONCAT(first, ' ', last) ILIKE %s
    """
    like = f"%{query}%"
    with db.get_cursor() as cur:
        cur.execute(sql, (like, like))
        return cur.fetchall()


def list_contacts():
    with db.get_cursor() as cur:
        cur.execute("""
            SELECT id, CONCAT(first, ' ', last) AS name
            FROM contacts_table ORDER BY id
        """)
        return cur.fetchall()


storage_types = ["Freezer", "Fridge", "Dry"]
DATA_ZONES = {'freezer': [], 'fridge': [], 'dry': []}
item_types = ["Consumable", "Unconsumable"]
value_levels = ["High", "Mid", "Low"]
next_id = 4


@basic_site.route('/favicon.ico')
def favicon():
    return redirect(url_for('static', filename='favicon.ico'))


def flash_messages():
    messages = get_flashed_messages(with_categories=True)
    if not messages:
        return ""
    return Markup("".join(
        f'<div style="padding: 10px; margin: 10px 0; border-radius: 4px; '
        f'background: {"#d4edda" if cat=="success" else "#f8d7da"}; '
        f'color: {"#155724" if cat=="success" else "#721c24"};">{escape(msg)}</div>'
        for cat, msg in messages
    ))


@basic_site.route('/dash', methods=['GET'])
def index():
    create_tables()
    return render_template('dash_template.html')


@basic_site.route('/contacts')
def contacts():
    try:
        rows = list_contacts()
        contacts_html = "".join(
            f"<tr><td>{c['id']}</td>"
            f"<td><a href='/contactsDetail/{c['id']}'>{escape(c['name'])}</a></td></tr>"
            for c in rows
        ) or "<tr><td colspan='2'>No contacts found</td></tr>"
        return render_template('contacts_template.html',
                               contacts_html=Markup(contacts_html))
    except Exception:
        logger.exception("Failed to load contacts")
        return render_template('contacts_template.html', titleText="Contacts",
                               bodyText="Database unavailable")


@basic_site.route('/about')
def about():
    return render_template('about_template.html', titleText="About",
                           server_id=random.randint(1000, 9999))


@basic_site.route('/now', methods=["GET", "POST"])
def now():
    global next_id
    title_text = "Now; Current Time"
    use_body = Markup(f"<h2>⏰ {time.strftime('%H:%M:%S %Z')}</h2>")

    if request.method == "POST":
        action = request.form.get("action")
        if action == "add":
            zone = request.form.get("storage_types")
            item_name = request.form.get("item")
            if zone and item_name:
                DATA_ZONES.setdefault(zone.lower(), []).append(
                    {"id": next_id, "name": item_name})
                next_id += 1
                flash("Added Successfully!", "success")
        elif action == "edit":
            zone = request.form.get("zone")
            item_id = int(request.form.get("item_id", 0))
            new_name = request.form.get("item")
            for item in DATA_ZONES.get(zone, []):
                if item["id"] == item_id:
                    item["name"] = new_name
                    flash("Item updated", "success")
                    break
        elif action == "delete":
            zone = request.form.get("zone")
            item_id = int(request.form.get("item_id", 0))
            if zone in DATA_ZONES:
                DATA_ZONES[zone] = [i for i in DATA_ZONES[zone]
                                    if i["id"] != item_id]
                flash("Item deleted", "info")
        return redirect(url_for("basic_site.now"))

    zones_display = ", ".join(f"{z} ({len(items)})"
                              for z, items in DATA_ZONES.items())
    parts = []
    for z, items in DATA_ZONES.items():
        parts.append(f"<h3>{escape(z)}</h3><ul>")
        for i in items:
            name = escape(i["name"])
            parts.append(
                f'<li><span id="item-{z}-{i["id"]}">{name}</span> '
                f'<button onclick="updateItem(\'{z}\', {i["id"]}, '
                f'prompt(\'New name:\', \'{name}\'))">Edit</button></li>')
        parts.append("</ul>")

    return render_template('now_template.html',
                           zones_display=zones_display,
                           zones_html=Markup("".join(parts)),
                           titleText=title_text,
                           bodyText=use_body,
                           storageTypes=list(DATA_ZONES.keys()),
                           itemTypes=item_types,
                           valueLevels=value_levels)
