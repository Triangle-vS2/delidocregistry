#!/usr/bin/env python3
import os, logging, psyogp
from os import read
from time import time
from pathlib import Path
from typing import optional
from contextlib import contextmanager 
from flask import flask, render_template, request

# global env fn

logger = logging.getLogger(__name__)
class DatabaseManager:
  def __init__(self, config_file='contacts.cfg'):
    self.connection = None
    self.config_file = config_file
    self._connect()
  def _connect(self):
    import configparser
    config = configparser.ConfigParser()
    config.read(self.config_file)

    delidocdb_cfg = config["database"]

    self.connection = pymysql.connect(
      host=delidocdb_cfg['host'],
      user=delidocdb_cfg['user'],
      password=delidocdb_cfg['pass'],
      database=delidocdb_cfg['db'],
      cursorclass=pymysql.cursors.DictCursor,
      autocommit=False)
  @contextmanager
  def get_cursor(self):
    if not self.connection or not self.connection.open:
      self._connect()
    cursor = self.connection.cursor(pymysql.cursors.DictCursor)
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
  def update_users(self, username:str, password:str, role:str, access_code:str, invoice_id:str):
    with db.get_cursor() as cursor:
      sql = "UPDATE users SET invoice_id = %s WHERE username = %s" 
      cursor.execute(sql, (invoice_id, username))
      return cursor.fetchall()
  def create_user(self, username:str, password:str, role:str, access_code:str, invoice_id:str):
    with db.get_cursor() as cursor:
      cursor.execute("USE delidocdb;")
      cursor.execute("""
        INSERT INTO users (username, password, role, access_code, invoice_id)
          VALUES (%s, %s, %s, %s, %s)
          """, (username, password, role, access_code, invoice_id))
  def get_table_names(self):
    with self.get_cursor() as cur:
      cur.execute("SHOW TABLES")
      return [list(row.values())[0] for row in cur.fetchall()]
  def describe_table(self, table_name):
    with self.get_cursor() as cur:
      cur.execute(f"DESCRIBE `{table_name}`;")
      return cur.fetchall()
  def get_table(self, table_name):
    with self.get_cursor() as cur:
      cur.execute(f"SHOW COLUMNS FROM `{table_name}`;")
      cur.execute(f"SELECT * FROM `{table_name}`;")
      return cur.fetchall()
  def drop_tables(self):
    with self.get_cursor() as cursor:
      cursor.execute(f"USE delidocdb;")
      cursor.execute("""DROP TABLE IF EXISTS zones, items, inventory_items, contactsTable, stock_orders, orders;""")
  def drop_finance_table(self):
    with self.get_cursor() as cursor:
      cursor.execute(f"USE delidocdb;")
      cursor.execute("""DROP TABLE IF EXISTS stock_orders;""")
  def drop_department_table(self):
    with self.get_cursor() as cursor:
      cursor.execute("USE delidocdb;")
      cursor.execute("""DROP TABLE IF EXISTS department;""")
  def drop_users_table(self):
            with self.get_cursor() as cursor:
                cursor.execute(f"USE delidocdb;")
                cursor.execute("""DROP TABLE IF EXISTS users;""")
  def close(self):
            if self.connection and self.connection.open:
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
    app.secret_key = os.urandom(24)  # CSRF protection
    app.register_blueprint(auth)  # Register auth routes
    app.register_blueprint(zone_bp)  # Register zone routes
    app.register_blueprint(basic_site)
    app.register_blueprint(backend_site)
    app.register_blueprint(finance)
    app.register_blueprint(scoreboard_bp)  # Register scoreboard routes
    cnx = None

    @app.after_request
    def add_custom_header(response):
        response.headers["X-Inventory-App-main"] = "test-lab"
        return response
    @app.route("/debug/inventory")
    def debug_inventory():
        rows = db.get_all_inventory()  # returns list of dicts
        return render_template("debug_template.html", rows=rows)
# make tables editable if access is granted
    @app.route("/debug/tables", methods=['GET', 'POST'])
    def debug_tables():
        tables = db.get_table_names()
        if request.method =='GET':
            run_flag = request.args.get('run')
            if run_flag == '1':
                db.create_tables()
            elif run_flag == '2':
                db.drop_tables()
                db.drop_users_table()
                db.drop_finance_table()
                db.drop_department_table()
        return render_template("table_selector.html", tables=tables)
    @app.route("/debug/tables/<table_name>")
    def debug_show_table(table_name):
        description = db.describe_table(table_name)
        rows = db.get_table(table_name)
        '''
        if table_name = "<table_name>"
            column = input("enter the desired column you want to change; > ")
            row = input("what row will be changed? >")
            new_data = input("Enter the new data that will be inserted into the field; >")
            db.update_table(column, row)
        else:
            continue
        '''
        return render_template("debug_table.html", table_name=table_name, rows=rows, description=description)


    """Pulls json files"""
    DATA_DIR = Path("data")
    JSON_FILES_DIR = Path("json_files")
    DATA_DIR.mkdir(exist_ok=True)
    logger = logging.getLogger(__name__)

    #   Variables
    
    # user_input_storage_locations = input("Customize your database for your business; -> ")
    storage_types = ["Freezer", "Fridge", "Dry"]
    DATA_ZONES = {'freezer': [], 'fridge': [], 'dry': []}
    item_types = ["Consumable", "Unconsumable"]
    value_levels = ["High", "Mid", "Low"]
    next_id = 4

    try:
        db._connect()
        # logger.info(" Database connected")
    except Exception as e:
        logger.warning(f"Database unavailable: {e}")
        raise
    port = int(os.environ.get('PORT', 5000))
    # debug = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'
    # Start server
    app.run(host='0.0.0.0', port=port, debug=True)

"""
git commit -m "comment; login feature and finance heatmap"
git init
git push origin master --force
git commit -m "comment; commit updates

"""
