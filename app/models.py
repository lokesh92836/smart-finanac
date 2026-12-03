from datetime import date, datetime, timezone
from decimal import Decimal
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager


def utc_now() -> datetime:
    """Return timezone-naive UTC datetime compatible with both SQLite and PostgreSQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


DEFAULT_INCOME_CATEGORIES = [
    ("Salary", "fa-briefcase", "#10b981"),
    ("Business", "fa-building", "#059669"),
    ("Freelancing", "fa-laptop-code", "#0ea5e9"),
    ("Investments", "fa-chart-line", "#6366f1"),
    ("Other income", "fa-wallet", "#14b8a6"),
]

DEFAULT_EXPENSE_CATEGORIES = [
    ("Food", "fa-utensils", "#f59e0b"),
    ("Shopping", "fa-bag-shopping", "#ec4899"),
    ("Transportation", "fa-car", "#3b82f6"),
    ("Education", "fa-graduation-cap", "#8b5cf6"),
    ("Entertainment", "fa-film", "#f43f5e"),
    ("Healthcare", "fa-heart-pulse", "#ef4444"),
    ("Rent", "fa-house", "#1e3a8a"),
    ("Bills", "fa-file-invoice-dollar", "#0284c7"),
    ("Travel", "fa-plane-departure", "#06b6d4"),
    ("Other expenses", "fa-receipt", "#64748b"),
]

PAYMENT_METHODS = [
    "Cash",
    "Debit Card",
    "Credit Card",
    "Bank Transfer",
    "Digital Wallet",
    "Check",
    "Other",
]

CURRENCY_SYMBOLS = {
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "INR": "₹",
    "CAD": "C$",
    "AUD": "A$",
    "JPY": "¥",
}


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    currency = db.Column(db.String(10), nullable=False, default="USD")
    theme_preference = db.Column(db.String(10), nullable=False, default="light")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    categories = db.relationship(
        "Category", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )
    transactions = db.relationship(
        "Transaction", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )
    budgets = db.relationship(
        "Budget", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )
    savings_goals = db.relationship(
        "SavingsGoal", backref="user", lazy="dynamic", cascade="all, delete-orphan"
    )
    recurring_transactions = db.relationship(
        "RecurringTransaction",
        backref="user",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)

    @property
    def currency_symbol(self) -> str:
        return CURRENCY_SYMBOLS.get(self.currency, "$")

    def seed_default_categories(self) -> None:
        """Create default income and expense categories for a newly registered user."""
        existing = {
            (c.name.lower(), c.type)
            for c in Category.query.filter_by(user_id=self.id).all()
        }
        to_add = []
        for name, icon, color in DEFAULT_INCOME_CATEGORIES:
            if (name.lower(), "income") not in existing:
                to_add.append(
                    Category(
                        user_id=self.id,
                        name=name,
                        type="income",
                        icon=icon,
                        color=color,
                        is_default=True,
                    )
                )
        for name, icon, color in DEFAULT_EXPENSE_CATEGORIES:
            if (name.lower(), "expense") not in existing:
                to_add.append(
                    Category(
                        user_id=self.id,
                        name=name,
                        type="expense",
                        icon=icon,
                        color=color,
                        is_default=True,
                    )
                )
        if to_add:
            db.session.add_all(to_add)
            db.session.commit()

    def __repr__(self) -> str:
        return f"<User {self.email}>"


@login_manager.user_loader
def load_user(user_id: str):
    if not user_id or not str(user_id).isdigit():
        return None
    return db.session.get(User, int(user_id))


class Category(db.Model):
    __tablename__ = "categories"
    __table_args__ = (
        db.UniqueConstraint("user_id", "name", "type", name="uq_user_category_name_type"),
        db.CheckConstraint("type IN ('income', 'expense')", name="ck_category_type"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = db.Column(db.String(80), nullable=False)
    type = db.Column(db.String(20), nullable=False)
    icon = db.Column(db.String(50), nullable=False, default="fa-tag")
    color = db.Column(db.String(20), nullable=False, default="#1e3a8a")
    is_default = db.Column(db.Boolean, nullable=False, default=False)

    transactions = db.relationship("Transaction", backref="category", lazy="dynamic")
    budgets = db.relationship(
        "Budget", backref="category", lazy="dynamic", cascade="all, delete-orphan"
    )
    recurring_transactions = db.relationship(
        "RecurringTransaction",
        backref="category",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Category {self.name} ({self.type})>"


class RecurringTransaction(db.Model):
    __tablename__ = "recurring_transactions"
    __table_args__ = (
        db.CheckConstraint("type IN ('income', 'expense')", name="ck_recurring_type"),
        db.CheckConstraint(
            "frequency IN ('daily', 'weekly', 'monthly', 'yearly')",
            name="ck_recurring_frequency",
        ),
        db.CheckConstraint("amount > 0", name="ck_recurring_amount_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="CASCADE"), nullable=False
    )
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    type = db.Column(db.String(20), nullable=False)
    description = db.Column(db.String(500), nullable=True, default="")
    payment_method = db.Column(db.String(50), nullable=True, default="Bank Transfer")
    frequency = db.Column(db.String(20), nullable=False, default="monthly")
    start_date = db.Column(db.Date, nullable=False, default=date.today)
    next_due_date = db.Column(db.Date, nullable=False, default=date.today)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    generated_transactions = db.relationship(
        "Transaction", backref="recurring_rule", lazy="dynamic"
    )

    def __repr__(self) -> str:
        return f"<RecurringTransaction {self.type} {self.amount} {self.frequency}>"


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (
        db.CheckConstraint("type IN ('income', 'expense')", name="ck_transaction_type"),
        db.CheckConstraint("amount > 0", name="ck_transaction_amount_positive"),
        db.Index("ix_transactions_user_date", "user_id", "transaction_date"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    type = db.Column(db.String(20), nullable=False)
    description = db.Column(db.String(500), nullable=True, default="")
    payment_method = db.Column(db.String(50), nullable=True, default="Cash")
    transaction_date = db.Column(db.Date, nullable=False, default=date.today, index=True)
    receipt_filename = db.Column(db.String(255), nullable=True)
    is_recurring = db.Column(db.Boolean, nullable=False, default=False)
    recurring_id = db.Column(
        db.Integer,
        db.ForeignKey("recurring_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    @property
    def decimal_amount(self) -> Decimal:
        return Decimal(self.amount or 0).quantize(Decimal("0.01"))

    def __repr__(self) -> str:
        return f"<Transaction {self.id} {self.type} {self.amount}>"


class Budget(db.Model):
    __tablename__ = "budgets"
    __table_args__ = (
        db.CheckConstraint("amount > 0", name="ck_budget_amount_positive"),
        db.CheckConstraint("month >= 1 AND month <= 12", name="ck_budget_month_range"),
        db.CheckConstraint("year >= 2000 AND year <= 2100", name="ck_budget_year_range"),
        db.Index("ix_budgets_user_period", "user_id", "year", "month", "category_id"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id = db.Column(
        db.Integer, db.ForeignKey("categories.id", ondelete="CASCADE"), nullable=True, index=True
    )
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    @property
    def decimal_amount(self) -> Decimal:
        return Decimal(self.amount or 0).quantize(Decimal("0.01"))

    def __repr__(self) -> str:
        scope = self.category.name if self.category else "Overall"
        return f"<Budget {scope} {self.month}/{self.year}: {self.amount}>"


class SavingsGoal(db.Model):
    __tablename__ = "savings_goals"
    __table_args__ = (
        db.CheckConstraint("target_amount > 0", name="ck_goal_target_positive"),
        db.CheckConstraint("saved_amount >= 0", name="ck_goal_saved_non_negative"),
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False)
    target_amount = db.Column(db.Numeric(12, 2), nullable=False)
    saved_amount = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    target_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    @property
    def decimal_target(self) -> Decimal:
        return Decimal(self.target_amount or 0).quantize(Decimal("0.01"))

    @property
    def decimal_saved(self) -> Decimal:
        return Decimal(self.saved_amount or 0).quantize(Decimal("0.01"))

    @property
    def completion_percentage(self) -> Decimal:
        if self.decimal_target <= Decimal("0.00"):
            return Decimal("0.00")
        pct = (self.decimal_saved / self.decimal_target) * Decimal("100")
        return min(pct, Decimal("100.00")).quantize(Decimal("0.01"))

    @property
    def remaining_amount(self) -> Decimal:
        rem = self.decimal_target - self.decimal_saved
        return max(rem, Decimal("0.00")).quantize(Decimal("0.01"))

    def __repr__(self) -> str:
        return f"<SavingsGoal {self.title} {self.saved_amount}/{self.target_amount}>"
