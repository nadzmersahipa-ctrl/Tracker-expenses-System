import asyncio
import os
import re
from datetime import date, datetime
from functools import wraps

from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from edge_tts import Communicate
from flask import Flask, Response, flash, g, jsonify, redirect, render_template, request, session, url_for
from groq import Groq
from flask_wtf.csrf import CSRFProtect
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()


class DatabaseUnavailable(RuntimeError):
    pass


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or os.urandom(32),
        MONGO_URI=os.getenv("MONGO_URI", ""),
        MONGO_DATABASE=os.getenv("MONGO_DATABASE", "expense_tracker"),
        GROQ_API_KEY=os.getenv("GROQ_API_KEY", ""),
        GROQ_MODEL=os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"),
        EDGE_TTS_VOICE=os.getenv("EDGE_TTS_VOICE", "en-PH-JamesNeural"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )
    if test_config:
        app.config.update(test_config)
    CSRFProtect(app)

    @app.before_request
    def load_user():
        g.user = None
        user_id = session.get("user_id")
        if user_id:
            try:
                g.user = get_db().users.find_one({"_id": ObjectId(user_id)})
            except InvalidId:
                session.clear()

    @app.errorhandler(DatabaseUnavailable)
    @app.errorhandler(PyMongoError)
    def database_error(_error):
        return render_template("error.html", message="Hindi maabot ang database. Tingnan ang MONGO_URI at MongoDB Atlas network access."), 503

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not g.user:
                return redirect(url_for("login"))
            return view(*args, **kwargs)
        return wrapped

    def parse_amount(value):
        try:
            amount = round(float(value), 2)
        except (TypeError, ValueError):
            return None
        return amount if 0 < amount <= 1_000_000_000 else None

    def get_db():
        if not app.config["MONGO_URI"]:
            raise DatabaseUnavailable("MONGO_URI is not configured")
        if "database" not in g:
            if "mongo_client" not in app.extensions:
                app.extensions["mongo_client"] = MongoClient(
                    app.config["MONGO_URI"], serverSelectionTimeoutMS=3000
                )
            g.database = app.extensions["mongo_client"][app.config["MONGO_DATABASE"]]
            if not app.extensions.get("indexes_ready"):
                g.database.users.create_index("email", unique=True)
                g.database.transactions.create_index([("user_id", 1), ("date", -1)])
                g.database.budgets.create_index(
                    [("user_id", 1), ("category", 1), ("month", 1)], unique=True
                )
                g.database.categories.create_index([("user_id", 1), ("name", 1)], unique=True)
                app.extensions["indexes_ready"] = True
        return g.database

    @app.route("/")
    def index():
        return redirect(url_for("dashboard" if g.user else "login"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            name = request.form.get("name", "").strip()[:80]
            email = request.form.get("email", "").strip().lower()[:254]
            password = request.form.get("password", "")
            if not name or "@" not in email or len(password) < 8:
                flash("Ilagay ang pangalan, valid na email, at password na hindi bababa sa 8 character.", "error")
            else:
                try:
                    user_id = get_db().users.insert_one({
                        "name": name,
                        "email": email,
                        "password_hash": generate_password_hash(password),
                        "created_at": datetime.utcnow(),
                    }).inserted_id
                    session.clear()
                    session["user_id"] = str(user_id)
                    return redirect(url_for("dashboard"))
                except DuplicateKeyError:
                    flash("May account na gamit ang email na ito.", "error")
            return render_template("auth.html", mode="register")
        return render_template("auth.html", mode="register")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            user = get_db().users.find_one({"email": email})
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                session.clear()
                session["user_id"] = str(user["_id"])
                return redirect(url_for("dashboard"))
            flash("Hindi tugma ang email o password.", "error")
        return render_template("auth.html", mode="login")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        user_id = g.user["_id"]
        transactions = list(db.transactions.find({"user_id": user_id}).sort("date", -1).limit(100))
        today = date.today()
        month_start = datetime(today.year, today.month, 1)
        next_month = datetime(today.year + (today.month == 12), today.month % 12 + 1, 1)
        month_rows = list(db.transactions.find({
            "user_id": user_id,
            "date": {"$gte": month_start, "$lt": next_month},
        }))
        income = sum(item["amount"] for item in month_rows if item["type"] == "income")
        expenses = sum(item["amount"] for item in month_rows if item["type"] == "expense")
        budgets = list(db.budgets.find({"user_id": user_id, "month": today.strftime("%Y-%m")}))
        category_totals = {}
        for item in month_rows:
            if item["type"] == "expense":
                category_totals[item["category"]] = category_totals.get(item["category"], 0) + item["amount"]
        return render_template(
            "dashboard.html", transactions=transactions[:6], income=income,
            expenses=expenses, balance=income - expenses, budgets=budgets,
            chart_labels=list(category_totals), chart_values=list(category_totals.values()),
        )

    @app.route("/transactions", methods=["GET", "POST"])
    @login_required
    def transactions():
        db = get_db()
        user_id = g.user["_id"]
        if request.method == "POST":
            kind = request.form.get("type", "")
            amount = parse_amount(request.form.get("amount"))
            try:
                transaction_date = datetime.combine(
                    date.fromisoformat(request.form.get("date", "")), datetime.min.time()
                )
            except ValueError:
                transaction_date = None
            category = request.form.get("category", "").strip()[:40]
            description = request.form.get("description", "").strip()[:160]
            if kind not in {"income", "expense"} or amount is None or not transaction_date or not category:
                flash("Suriin ang uri, halaga, petsa, at kategorya ng transaction.", "error")
            else:
                db.transactions.insert_one({
                    "user_id": user_id, "type": kind, "amount": amount,
                    "date": transaction_date, "category": category,
                    "description": description, "created_at": datetime.utcnow(),
                })
                flash("Nadagdag ang transaction.", "success")
                return redirect(url_for("transactions"))
        query = {"user_id": user_id}
        kind_filter = request.args.get("type", "")
        if kind_filter in {"income", "expense"}:
            query["type"] = kind_filter
        search = request.args.get("q", "").strip()[:80]
        if search:
            escaped_search = re.escape(search)
            query["$or"] = [
                {"category": {"$regex": escaped_search, "$options": "i"}},
                {"description": {"$regex": escaped_search, "$options": "i"}},
            ]
        rows = list(db.transactions.find(query).sort("date", -1).limit(250))
        categories = list(db.categories.find({"user_id": user_id}).sort("name", 1))
        return render_template("transactions.html", transactions=rows, today=date.today().isoformat(), categories=categories)

    @app.route("/transactions/<transaction_id>/edit", methods=["GET", "POST"])
    @login_required
    def edit_transaction(transaction_id):
        try:
            object_id = ObjectId(transaction_id)
        except InvalidId:
            flash("Hindi valid ang transaction.", "error")
            return redirect(url_for("transactions"))
        db = get_db()
        row = db.transactions.find_one({"_id": object_id, "user_id": g.user["_id"]})
        if not row:
            flash("Hindi makita ang transaction.", "error")
            return redirect(url_for("transactions"))
        if request.method == "POST":
            kind = request.form.get("type", "")
            amount = parse_amount(request.form.get("amount"))
            category = request.form.get("category", "").strip()[:40]
            description = request.form.get("description", "").strip()[:160]
            try:
                transaction_date = datetime.combine(
                    date.fromisoformat(request.form.get("date", "")), datetime.min.time()
                )
            except ValueError:
                transaction_date = None
            if kind not in {"income", "expense"} or amount is None or not category or not transaction_date:
                flash("Suriin ang uri, halaga, petsa, at kategorya ng transaction.", "error")
            else:
                db.transactions.update_one(
                    {"_id": object_id, "user_id": g.user["_id"]},
                    {"$set": {"type": kind, "amount": amount, "date": transaction_date,
                              "category": category, "description": description}},
                )
                flash("Na-update ang transaction.", "success")
                return redirect(url_for("transactions"))
        categories = list(db.categories.find({"user_id": g.user["_id"]}).sort("name", 1))
        return render_template("edit_transaction.html", transaction=row, categories=categories)

    @app.post("/transactions/<transaction_id>/delete")
    @login_required
    def delete_transaction(transaction_id):
        try:
            get_db().transactions.delete_one({"_id": ObjectId(transaction_id), "user_id": g.user["_id"]})
            flash("Na-delete ang transaction.", "success")
        except InvalidId:
            flash("Hindi valid ang transaction.", "error")
        return redirect(url_for("transactions"))

    @app.route("/categories", methods=["GET", "POST"])
    @login_required
    def categories():
        db = get_db()
        user_id = g.user["_id"]
        if request.method == "POST":
            name = request.form.get("name", "").strip()[:40]
            if not name:
                flash("Maglagay ng pangalan ng kategorya.", "error")
            else:
                try:
                    db.categories.insert_one({"user_id": user_id, "name": name, "created_at": datetime.utcnow()})
                    flash("Nadagdag ang kategorya.", "success")
                    return redirect(url_for("categories"))
                except DuplicateKeyError:
                    flash("May kategorya na kapangalan nito.", "error")
        rows = list(db.categories.find({"user_id": user_id}).sort("name", 1))
        return render_template("categories.html", categories=rows)

    @app.post("/categories/<category_id>/delete")
    @login_required
    def delete_category(category_id):
        try:
            db = get_db()
            category = db.categories.find_one({"_id": ObjectId(category_id), "user_id": g.user["_id"]})
            if category:
                used = db.transactions.find_one({"user_id": g.user["_id"], "category": category["name"]})
                if used:
                    flash("Hindi ma-delete ang kategoryang ginagamit ng transaction.", "error")
                else:
                    db.categories.delete_one({"_id": category["_id"], "user_id": g.user["_id"]})
                    flash("Na-delete ang kategorya.", "success")
        except InvalidId:
            flash("Hindi valid ang kategorya.", "error")
        return redirect(url_for("categories"))

    @app.route("/budgets", methods=["GET", "POST"])
    @login_required
    def budgets():
        db = get_db()
        user_id = g.user["_id"]
        month = request.form.get("month", date.today().strftime("%Y-%m")) if request.method == "POST" else date.today().strftime("%Y-%m")
        if request.method == "POST":
            category = request.form.get("category", "").strip()[:40]
            limit = parse_amount(request.form.get("limit"))
            try:
                date.fromisoformat(month + "-01")
            except ValueError:
                month = ""
            if not category or not limit or not month:
                flash("Suriin ang kategorya, buwan, at budget limit.", "error")
            else:
                db.budgets.update_one(
                    {"user_id": user_id, "category": category, "month": month},
                    {"$set": {"limit": limit, "updated_at": datetime.utcnow()}}, upsert=True,
                )
                flash("Na-save ang budget.", "success")
                return redirect(url_for("budgets"))
        budget_rows = list(db.budgets.find({"user_id": user_id, "month": month}).sort("category", 1))
        expense_rows = list(db.transactions.find({"user_id": user_id, "type": "expense"}))
        spent = {}
        for item in expense_rows:
            if item["date"].strftime("%Y-%m") == month:
                spent[item["category"]] = spent.get(item["category"], 0) + item["amount"]
        for budget in budget_rows:
            budget["spent"] = spent.get(budget["category"], 0)
        categories = list(db.categories.find({"user_id": user_id}).sort("name", 1))
        return render_template("budgets.html", budgets=budget_rows, month=month, categories=categories)

    @app.route("/reports")
    @login_required
    def reports():
        year = request.args.get("year", str(date.today().year))
        try:
            selected_year = int(year)
            if selected_year < 2000 or selected_year > 2100:
                raise ValueError
        except ValueError:
            selected_year = date.today().year
        rows = list(get_db().transactions.find({"user_id": g.user["_id"]}))
        monthly = [{"income": 0.0, "expense": 0.0} for _ in range(12)]
        for item in rows:
            if item["date"].year == selected_year:
                monthly[item["date"].month - 1][item["type"]] += item["amount"]
        return render_template("reports.html", year=selected_year, monthly=monthly)

    @app.post("/api/assistant")
    @login_required
    def assistant():
        if not app.config["GROQ_API_KEY"]:
            return jsonify(error="Hindi pa naka-configure ang Groq API key."), 503
        question = request.json.get("question", "").strip()[:500] if request.is_json else ""
        if not question:
            return jsonify(error="Maglagay ng tanong."), 400
        month = date.today().strftime("%Y-%m")
        rows = list(get_db().transactions.find({"user_id": g.user["_id"]}))
        current = [item for item in rows if item["date"].strftime("%Y-%m") == month]
        income = sum(item["amount"] for item in current if item["type"] == "income")
        expenses = sum(item["amount"] for item in current if item["type"] == "expense")
        try:
            client = Groq(api_key=app.config["GROQ_API_KEY"])
            completion = client.chat.completions.create(
                model=app.config["GROQ_MODEL"],
                messages=[
                    {"role": "system", "content": "You are a supportive personal finance assistant. Give practical, non-judgmental guidance. Do not claim to be a licensed financial adviser. The user's data is aggregate only."},
                    {"role": "user", "content": f"This month's income: {income:.2f}; expenses: {expenses:.2f}; net: {income - expenses:.2f}. Question: {question}"},
                ],
                max_tokens=500,
            )
            return jsonify(answer=completion.choices[0].message.content)
        except Exception:
            app.logger.exception("Groq assistant request failed")
            return jsonify(error="Hindi makakonekta sa AI assistant ngayon."), 502

    @app.post("/api/voice")
    @login_required
    def voice():
        text = request.json.get("text", "").strip()[:1200] if request.is_json else ""
        if not text:
            return jsonify(error="Walang text na babasahin."), 400

        async def synthesize():
            audio = bytearray()
            async for chunk in Communicate(text, app.config["EDGE_TTS_VOICE"]).stream():
                if chunk["type"] == "audio":
                    audio.extend(chunk["data"])
            return bytes(audio)

        try:
            audio_bytes = asyncio.run(synthesize())
            return Response(audio_bytes, mimetype="audio/mpeg")
        except Exception:
            app.logger.exception("Edge TTS request failed")
            return jsonify(error="Hindi available ang voice output ngayon."), 502

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")