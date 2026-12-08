#!/usr/bin/env python3
import os, logging
from pathlib import Path
from contextlib import contextmanager
import configparser

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash
from flask import Flask, render_template, request, abort

db = DatabaseManager()
app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]

# from routes.auth_routes import auth
from routes.basic_site import basic_site
from routes.backend_site import backend_site
# from routes.zone_routes import zone_bp
# from routes.finance_routes import finance
from routes.scoreboard import scoreboard_bp
for bp in (basic_site, backend_site): 
    app.register_blueprint(bp)
# auth, zone_bp, finance, scoreboard_bp
# ... after_request and debug routes ...

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)))


logger = logging.getLogger(__name__)


class DatabaseManager:
    def __init__(self, config_file='contacts.cfg'):
        self.connection = None
        self.config_file = config_file
        self._connect()

    # def _connect(self):
    #     config = configparser.ConfigParser()
    #     config.read(self.config_file)
    #     cfg = config["database"]
    #     self.connection = psycopg2.connect(
    #         host=cfg['host'],
    #         user=cfg['user'],
    #         password=cfg['pass'],
    #         dbname=cfg['db'],
    #         port=cfg.get('port', '5432'),
    #         cursor_factory=RealDictCursor,
    #     )
    #     self.connection.autocommit = False

    def _connect(self):
        url = os.environ.get("DATABASE_URL")
        if url:
            self.connection = psycopg2.connect(url, cursor_factory=RealDictCursor)
        else:
            config = configparser.ConfigParser()
            config.read(self.config_file)
            cfg = config["database"]
            self.connection = psycopg2.connect(
            host=cfg['host'], user=cfg['user'], password=cfg['pass'],
            dbname=cfg['db'], port=cfg.get('port', '5432'),
            cursor_factory=RealDictCursor)
            self.connection.autocommit = False

    @contextmanager
    def get_cursor(self):
        if not self.connection or self.connection.closed:
            self._connect()
        cursor = self.connection.cursor()
        try:
            yield cursor
            self.connection.commit()
        except Exception as e:
            logger.error(f"Database error: {e}")
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    def execute_query(self, query: str, params=None) -> list[dict]:
        with self.get_cursor() as cursor:
            cursor.execute(query, params or ())
            return cursor.fetchall()

    # ---------- Users ----------
    def update_users(self, username: str, invoice_id: str):
        with self.get_cursor() as cursor:
            cursor.execute(
                "UPDATE users SET invoice_id = %s WHERE username = %s",
                (invoice_id, username))
            return cursor.rowcount

    def create_user(self, username: str, password: str, role: str,
                    access_code: str, invoice_id: str):
        with self.get_cursor() as cursor:
            cursor.execute(
                """INSERT INTO users (username, password, role, access_code, invoice_id)
                   VALUES (%s, %s, %s, %s, %s)""",
                (username, generate_password_hash(password), role,
                 access_code, invoice_id))

    # ---------- Schema ----------
    def create_tables(self):
        with self.get_cursor() as cursor:
            cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username VARCHAR(255) UNIQUE NOT NULL,
                password VARCHAR(255) NOT NULL,
                role VARCHAR(64),
                access_code VARCHAR(64),
                invoice_id VARCHAR(64)
            );""")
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

    def get_all_inventory(self):
        return self.execute_query("SELECT * FROM items ORDER BY id")

    def get_table_names(self):
        with self.get_cursor() as cur:
            cur.execute("""SELECT table_name FROM information_schema.tables
                           WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                           ORDER BY table_name""")
            return [row["table_name"] for row in cur.fetchall()]

    def describe_table(self, table_name):
        with self.get_cursor() as cur:
            cur.execute("""SELECT column_name, data_type, is_nullable, column_default
                           FROM information_schema.columns
                           WHERE table_schema = 'public' AND table_name = %s
                           ORDER BY ordinal_position""", (table_name,))
            return cur.fetchall()

    def get_table(self, table_name):
        with self.get_cursor() as cur:
            cur.execute(sql.SQL("SELECT * FROM {}").format(sql.Identifier(table_name)))
            return cur.fetchall()

    def _drop(self, *tables):
        with self.get_cursor() as cur:
            for t in tables:
                cur.execute(sql.SQL("DROP TABLE IF EXISTS {} CASCADE")
                            .format(sql.Identifier(t)))

    def drop_tables(self):
        self._drop("zones", "items", "inventory_items",
                   "contacts_table", "stock_orders", "orders")

    def drop_finance_table(self):
        self._drop("stock_orders")

    def drop_department_table(self):
        self._drop("department")

    def drop_users_table(self):
        self._drop("users")

    def close(self):
        if self.connection and not self.connection.closed:
            self.connection.close()


if __name__ == "__main__":
    db = DatabaseManager()
    from helpers.db import build_summary
    from routes.auth_routes import auth
    from routes.basic_site import basic_site, flash_messages
    from routes.backend_site import backend_site
    from routes.zone_routes import zone_bp, zone
    from routes.finance_routes import finance
    from routes.scoreboard import scoreboard_bp

    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY") or os.urandom(24)
    for bp in (auth, zone_bp, basic_site, backend_site, finance, scoreboard_bp):
        app.register_blueprint(bp)

    @app.after_request
    def add_custom_header(response):
        response.headers["X-Inventory-App-main"] = "test-lab"
        return response

    def require_debug():
        if os.environ.get("ENABLE_DEBUG_ROUTES") != "1":
            abort(404)

    @app.route("/debug/inventory")
    def debug_inventory():
        require_debug()
        return render_template("debug_template.html", rows=db.get_all_inventory())

    @app.route("/debug/tables", methods=['GET', 'POST'])
    def debug_tables():
        require_debug()
        if request.method == 'GET':
            run_flag = request.args.get('run')
            if run_flag == '1':
                db.create_tables()
            elif run_flag == '2':
                db.drop_tables()
                db.drop_users_table()
                db.drop_finance_table()
                db.drop_department_table()
        tables = db.get_table_names()
        return render_template("table_selector.html", tables=tables)

    @app.route("/debug/tables/<table_name>")
    def debug_show_table(table_name):
        require_debug()
        if table_name not in db.get_table_names():
            abort(404)
        return render_template("debug_table.html", table_name=table_name,
                               rows=db.get_table(table_name),
                               description=db.describe_table(table_name))

    DATA_DIR = Path("data")
    JSON_FILES_DIR = Path("json_files")
    DATA_DIR.mkdir(exist_ok=True)

    storage_types = ["Freezer", "Fridge", "Dry"]
    DATA_ZONES = {'freezer': [], 'fridge': [], 'dry': []}
    item_types = ["Consumable", "Unconsumable"]
    value_levels = ["High", "Mid", "Low"]
    next_id = 4

    port = int(os.environ.get('PORT', 5000))
    app.run(host='127.0.0.1', port=port,
            debug=os.environ.get('FLASK_DEBUG') == '1')
