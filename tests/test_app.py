import io
import os
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import Budget, Category, RecurringTransaction, SavingsGoal, Transaction, User
from app.services.finance import (
    calculate_financial_summary,
    get_monthly_budget_progress,
    process_due_recurring_transactions,
)


def _extract_csrf(html_text: str) -> str:
    match = re.search(
        r'name=["\']csrf_token["\'][^>]*value=["\']([^"\']+)["\']', html_text
    )
    if match:
        return match.group(1)
    match_meta = re.search(
        r'meta\s+name=["\']csrf-token["\']\s+content=["\']([^"\']+)["\']', html_text
    )
    assert match_meta, "CSRF token not found in HTML response"
    return match_meta.group(1)


@pytest.fixture
def app(tmp_path):
    upload_dir = tmp_path / "receipts"
    upload_dir.mkdir(parents=True, exist_ok=True)
    application = create_app("testing")
    application.config.update(
        UPLOAD_FOLDER=str(upload_dir),
    )
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _register_and_login(client, name="Alice", email="alice@example.com", password="Password123!"):
    reg_page = client.get("/register")
    token = _extract_csrf(reg_page.get_data(as_text=True))
    res = client.post(
        "/register",
        data={
            "csrf_token": token,
            "name": name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )
    assert res.status_code == 200

    login_page = client.get("/login")
    token = _extract_csrf(login_page.get_data(as_text=True))
    res = client.post(
        "/login",
        data={
            "csrf_token": token,
            "email": email,
            "password": password,
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Financial Dashboard" in res.data
    return res


def test_registration_login_and_password_hashing(app, client):
    _register_and_login(client, name="Alice Finance", email="alice@example.com")

    with app.app_context():
        user = User.query.filter_by(email="alice@example.com").first()
        assert user is not None
        assert user.password_hash != "Password123!"
        assert user.check_password("Password123!")
        assert user.categories.count() == 15  # 5 income + 10 expense defaults


def test_add_edit_delete_income_and_expenses_with_receipt(app, client):
    _register_and_login(client)

    with app.app_context():
        user = User.query.filter_by(email="alice@example.com").first()
        salary_cat = Category.query.filter_by(
            user_id=user.id, name="Salary", type="income"
        ).first()
        food_cat = Category.query.filter_by(
            user_id=user.id, name="Food", type="expense"
        ).first()
        assert salary_cat and food_cat

    # Add Income
    add_page = client.get("/transactions/add?type=income")
    csrf_tok = _extract_csrf(add_page.get_data(as_text=True))
    res = client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "type": "income",
            "category_id": salary_cat.id,
            "amount": "5000.00",
            "transaction_date": date.today().isoformat(),
            "payment_method": "Bank Transfer",
            "description": "Monthly Salary",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Income record added successfully" in res.data

    # Add Expense with valid PNG receipt image
    img_buf = io.BytesIO()
    Image.new("RGB", (20, 20), color="navy").save(img_buf, format="PNG")
    img_buf.seek(0)

    add_exp = client.get("/transactions/add?type=expense")
    csrf_tok = _extract_csrf(add_exp.get_data(as_text=True))
    res = client.post(
        "/transactions/add",
        data={
            "csrf_token": csrf_tok,
            "type": "expense",
            "category_id": food_cat.id,
            "amount": "125.50",
            "transaction_date": date.today().isoformat(),
            "payment_method": "Credit Card",
            "description": "Grocery Run",
            "receipt": (img_buf, "receipt.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Expense record added successfully" in res.data

    with app.app_context():
        exp_tx = Transaction.query.filter_by(description="Grocery Run").first()
        assert exp_tx is not None
        assert exp_tx.decimal_amount == Decimal("125.50")
        assert exp_tx.receipt_filename is not None
        receipt_path = os.path.join(app.config["UPLOAD_FOLDER"], exp_tx.receipt_filename)
        assert os.path.isfile(receipt_path)
        exp_id = exp_tx.id

    # View receipt authorized
    receipt_res = client.get(f"/transactions/{exp_id}/receipt")
    assert receipt_res.status_code == 200
    receipt_res.close()

    # Edit transaction
    edit_page = client.get(f"/transactions/{exp_id}/edit")
    csrf_tok = _extract_csrf(edit_page.get_data(as_text=True))
    res = client.post(
        f"/transactions/{exp_id}/edit",
        data={
            "csrf_token": csrf_tok,
            "type": "expense",
            "category_id": food_cat.id,
            "amount": "150.25",
            "transaction_date": date.today().isoformat(),
            "payment_method": "Debit Card",
            "description": "Grocery Run Updated",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Grocery Run Updated" in res.data

    # Delete transaction
    del_res = client.post(
        f"/transactions/{exp_id}/delete",
        data={"csrf_token": csrf_tok},
        follow_redirects=True,
    )
    assert del_res.status_code == 200
    with app.app_context():
        assert db.session.get(Transaction, exp_id) is None
        assert not os.path.isfile(receipt_path)


def test_dashboard_decimal_calculations_and_date_filtering(app, client):
    _register_and_login(client)
    today = date.today()
    old_date = today - timedelta(days=90)

    with app.app_context():
        user = User.query.filter_by(email="alice@example.com").first()
        sal = Category.query.filter_by(user_id=user.id, name="Salary").first()
        rent = Category.query.filter_by(user_id=user.id, name="Rent").first()

        db.session.add_all(
            [
                Transaction(
                    user_id=user.id,
                    category_id=sal.id,
                    amount=Decimal("3000.10"),
                    type="income",
                    transaction_date=today,
                    description="Paycheck",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=rent.id,
                    amount=Decimal("1000.05"),
                    type="expense",
                    transaction_date=today,
                    description="Rent",
                ),
                Transaction(
                    user_id=user.id,
                    category_id=sal.id,
                    amount=Decimal("500.00"),
                    type="income",
                    transaction_date=old_date,
                    description="Old Bonus",
                ),
            ]
        )
        db.session.commit()

        summary_month = calculate_financial_summary(
            user.id, start_date=today.replace(day=1), end_date=today
        )
        assert summary_month["total_income"] == Decimal("3000.10")
        assert summary_month["total_expenses"] == Decimal("1000.05")
        assert summary_month["available_balance"] == Decimal("2000.05")
        assert summary_month["savings_percentage"] == Decimal("66.67")

        summary_all = calculate_financial_summary(user.id)
        assert summary_all["total_income"] == Decimal("3500.10")

    dash = client.get("/dashboard?preset=this_month")
    assert dash.status_code == 200
    assert b"3,000.10" in dash.data
    assert b"1,000.05" in dash.data
    assert b"2,000.05" in dash.data


def test_budget_warnings_and_exceeded_alerts(app, client):
    _register_and_login(client)
    today = date.today()

    with app.app_context():
        user = User.query.filter_by(email="alice@example.com").first()
        food = Category.query.filter_by(user_id=user.id, name="Food").first()
        shopping = Category.query.filter_by(user_id=user.id, name="Shopping").first()

        # Overall budget: 1000, Food budget: 200 (85% spent -> warning), Shopping: 100 (120% -> exceeded)
        db.session.add_all(
            [
                Budget(
                    user_id=user.id,
                    category_id=None,
                    amount=Decimal("1000.00"),
                    month=today.month,
                    year=today.year,
                ),
                Budget(
                    user_id=user.id,
                    category_id=food.id,
                    amount=Decimal("200.00"),
                    month=today.month,
                    year=today.year,
                ),
                Budget(
                    user_id=user.id,
                    category_id=shopping.id,
                    amount=Decimal("100.00"),
                    month=today.month,
                    year=today.year,
                ),
                Transaction(
                    user_id=user.id,
                    category_id=food.id,
                    amount=Decimal("170.00"),
                    type="expense",
                    transaction_date=today,
                ),
                Transaction(
                    user_id=user.id,
                    category_id=shopping.id,
                    amount=Decimal("120.00"),
                    type="expense",
                    transaction_date=today,
                ),
            ]
        )
        db.session.commit()

        progress = get_monthly_budget_progress(user.id, today.month, today.year)
        assert progress["overall"]["remaining_amount"] == Decimal("710.00")
        cat_map = {c["label"]: c for c in progress["categories"]}
        assert cat_map["Food"]["status"] == "warning"
        assert cat_map["Food"]["remaining_amount"] == Decimal("30.00")
        assert cat_map["Shopping"]["status"] == "exceeded"
        assert cat_map["Shopping"]["remaining_amount"] == Decimal("-20.00")
        assert len(progress["alerts"]) == 2

    res = client.get("/budgets")
    assert res.status_code == 200
    assert b"Budget Warning" in res.data
    assert b"Budget Exceeded" in res.data


def test_savings_goals_calculations_and_crud(app, client):
    _register_and_login(client)
    page = client.get("/savings")
    csrf_tok = _extract_csrf(page.get_data(as_text=True))

    res = client.post(
        "/savings",
        data={
            "csrf_token": csrf_tok,
            "title": "Emergency Fund",
            "target_amount": "1000.00",
            "saved_amount": "250.00",
            "target_date": (date.today() + timedelta(days=90)).isoformat(),
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Emergency Fund" in res.data

    with app.app_context():
        goal = SavingsGoal.query.filter_by(title="Emergency Fund").first()
        assert goal.completion_percentage == Decimal("25.00")
        assert goal.remaining_amount == Decimal("750.00")
        goal_id = goal.id

    # Contribute 250 more -> 50%
    res = client.post(
        f"/savings/{goal_id}/contribute",
        data={"csrf_token": csrf_tok, "amount": "250.00"},
        follow_redirects=True,
    )
    assert res.status_code == 200
    with app.app_context():
        goal = db.session.get(SavingsGoal, goal_id)
        assert goal.decimal_saved == Decimal("500.00")
        assert goal.completion_percentage == Decimal("50.00")


def test_reports_and_csv_export(app, client):
    _register_and_login(client)
    with app.app_context():
        user = User.query.filter_by(email="alice@example.com").first()
        food = Category.query.filter_by(user_id=user.id, name="Food").first()
        db.session.add(
            Transaction(
                user_id=user.id,
                category_id=food.id,
                amount=Decimal("42.75"),
                type="expense",
                description="Lunch Cafe",
                payment_method="Cash",
                transaction_date=date.today(),
            )
        )
        db.session.commit()

    rep = client.get("/reports?period=monthly")
    assert rep.status_code == 200
    assert b"Lunch Cafe" in rep.data

    csv_res = client.get("/reports/export/csv?period=monthly")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.content_type
    csv_text = csv_res.get_data(as_text=True)
    assert "Date,Type,Category,Amount,Payment Method,Description,Recurring" in csv_text
    assert "42.75" in csv_text
    assert "Lunch Cafe" in csv_text


def test_unauthorized_access_prevention(app, client):
    # Unauthenticated access redirects to login
    assert client.get("/dashboard").status_code == 302
    assert "/login" in client.get("/budgets").headers["Location"]

    # User A creates a transaction & savings goal
    _register_and_login(client, name="User A", email="usera@example.com")
    with app.app_context():
        user_a = User.query.filter_by(email="usera@example.com").first()
        cat_a = Category.query.filter_by(user_id=user_a.id, name="Food").first()
        tx_a = Transaction(
            user_id=user_a.id,
            category_id=cat_a.id,
            amount=Decimal("99.00"),
            type="expense",
            description="Secret A Expense",
            transaction_date=date.today(),
        )
        goal_a = SavingsGoal(
            user_id=user_a.id,
            title="Secret Goal A",
            target_amount=Decimal("500.00"),
            saved_amount=Decimal("100.00"),
        )
        db.session.add_all([tx_a, goal_a])
        db.session.commit()
        tx_a_id = tx_a.id
        goal_a_id = goal_a.id

    client.get("/logout", follow_redirects=True)

    # User B signs in and tries to access/modify User A's records
    _register_and_login(client, name="User B", email="userb@example.com")
    assert client.get(f"/transactions/{tx_a_id}/edit").status_code == 404

    dash_b = client.get("/dashboard")
    assert b"Secret A Expense" not in dash_b.data

    csrf_tok = _extract_csrf(dash_b.get_data(as_text=True))
    assert (
        client.post(
            f"/transactions/{tx_a_id}/delete", data={"csrf_token": csrf_tok}
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/savings/{goal_a_id}/delete", data={"csrf_token": csrf_tok}
        ).status_code
        == 404
    )


def test_recurring_transactions_materialize_automatically(app):
    with app.app_context():
        user = User(name="Rec User", email="rec@example.com")
        user.set_password("Password123!")
        db.session.add(user)
        db.session.commit()
        user.seed_default_categories()

        rent_cat = Category.query.filter_by(user_id=user.id, name="Rent").first()
        rule = RecurringTransaction(
            user_id=user.id,
            category_id=rent_cat.id,
            amount=Decimal("1200.00"),
            type="expense",
            description="Auto Rent",
            frequency="monthly",
            start_date=date.today(),
            next_due_date=date.today(),
            is_active=True,
        )
        db.session.add(rule)
        db.session.commit()

        count = process_due_recurring_transactions(user.id, as_of=date.today())
        assert count == 1
        tx = Transaction.query.filter_by(user_id=user.id, description="Auto Rent").first()
        assert tx is not None
        assert tx.is_recurring is True
        assert rule.next_due_date > date.today()


def test_sqlite_database_persistence(tmp_path):
    db_file = tmp_path / "persistent.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file}"
    try:
        app1 = create_app("development")
        with app1.app_context():
            u = User(name="Persist", email="persist@example.com")
            u.set_password("Password123!")
            db.session.add(u)
            db.session.commit()

        app2 = create_app("development")
        with app2.app_context():
            found = User.query.filter_by(email="persist@example.com").first()
            assert found is not None
            assert found.name == "Persist"
    finally:
        os.environ.pop("DATABASE_URL", None)


def test_all_pages_filters_and_profile_categories(app, client):
    _register_and_login(client, name="Nav User", email="nav@example.com")

    for url in [
        "/income",
        "/expenses",
        "/transactions",
        "/recurring",
        "/budgets",
        "/savings",
        "/reports?period=daily",
        "/reports?period=weekly",
        "/reports?period=yearly",
        "/profile",
        "/api/dashboard/charts",
    ]:
        res = client.get(url)
        assert res.status_code == 200, f"Failed GET {url}"

    # Add custom category & toggle dark theme
    prof = client.get("/profile")
    csrf_tok = _extract_csrf(prof.get_data(as_text=True))
    res = client.post(
        "/categories/add",
        data={
            "csrf_token": csrf_tok,
            "name": "Subscriptions",
            "type": "expense",
            "color": "#0ea5e9",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Subscriptions" in res.data

    theme_res = client.post(
        "/profile/theme",
        json={"theme": "dark"},
        headers={"X-CSRFToken": csrf_tok},
    )
    assert theme_res.status_code == 200
    assert theme_res.get_json()["theme"] == "dark"


def test_production_config_uses_proxy_fix(tmp_path):
    from werkzeug.middleware.proxy_fix import ProxyFix
    from config import _normalize_database_url

    assert _normalize_database_url("postgres://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert _normalize_database_url("postgresql://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert _normalize_database_url("postgresql+psycopg2://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"

    db_file = tmp_path / "prod.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_file}"
    try:
        prod_app = create_app("production")
        assert isinstance(prod_app.wsgi_app, ProxyFix)
        assert prod_app.config["DEBUG"] is False
        assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    finally:
        os.environ.pop("DATABASE_URL", None)

