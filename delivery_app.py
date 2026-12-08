import os, logging
from pathlib import Path

from flask import Flask, render_template, request, abort
from db_manager import DatabaseManager

logger = logging.getLogger(__name__)

db = DatabaseManager()
app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]

from routes.basic_site import basic_site
from routes.backend_site import backend_site
from routes.scoreboard import scoreboard_bp
# from routes.auth_routes import auth
# from routes.zone_routes import zone_bp
# from routes.finance_routes import finance

for bp in (basic_site, backend_site, scoreboard_bp):
    app.register_blueprint(bp)

Path("data").mkdir(exist_ok=True)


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


@app.route("/debug/tables", methods=['GET'])
def debug_tables():
    require_debug()
    run_flag = request.args.get('run')
    if run_flag == '1':
        db.create_tables()
    elif run_flag == '2':
        db.drop_tables()
        db.drop_users_table()
        db.drop_finance_table()
        db.drop_department_table()
    return render_template("table_selector.html", tables=db.get_table_names())


@app.route("/debug/tables/<table_name>")
def debug_show_table(table_name):
    require_debug()
    if table_name not in db.get_table_names():
        abort(404)
    return render_template("debug_table.html", table_name=table_name,
                           rows=db.get_table(table_name),
                           description=db.describe_table(table_name))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)),
            debug=os.environ.get("FLASK_DEBUG") == "1")
