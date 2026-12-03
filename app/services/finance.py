import calendar
import csv
import io
import os
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

from PIL import Image, UnidentifiedImageError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Budget, Category, RecurringTransaction, SavingsGoal, Transaction

ZERO = Decimal("0.00")
HUNDRED = Decimal("100.00")


def to_decimal(value) -> Decimal:
    """Safely convert numeric values into a 2-decimal-place Decimal."""
    if value is None:
        return ZERO
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def resolve_date_range(
    preset: Optional[str] = None,
    start_str: Optional[str] = None,
    end_str: Optional[str] = None,
    today: Optional[date] = None,
) -> Tuple[Optional[date], Optional[date], str]:
    """Resolve a dashboard or report date range from preset or custom strings."""
    ref = today or date.today()
    preset = (preset or "this_month").strip().lower()

    if preset == "custom" and (start_str or end_str):
        start_d = _parse_date(start_str)
        end_d = _parse_date(end_str)
        if start_d and end_d and start_d > end_d:
            start_d, end_d = end_d, start_d
        return start_d, end_d, "custom"

    if preset == "today":
        return ref, ref, "today"
    if preset == "this_week":
        start_d = ref - timedelta(days=ref.weekday())
        return start_d, ref, "this_week"
    if preset == "last_30_days":
        return ref - timedelta(days=29), ref, "last_30_days"
    if preset == "last_month":
        first_this = ref.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        first_prev = last_prev.replace(day=1)
        return first_prev, last_prev, "last_month"
    if preset == "this_year":
        return date(ref.year, 1, 1), ref, "this_year"
    if preset == "all_time":
        return None, None, "all_time"

    # Default: this_month
    first_this = ref.replace(day=1)
    last_day = calendar.monthrange(ref.year, ref.month)[1]
    return first_this, ref.replace(day=last_day), "this_month"


def _parse_date(val: Optional[str]) -> Optional[date]:
    if not val:
        return None
    try:
        return date.fromisoformat(val.strip())
    except ValueError:
        return None


def _advance_date(current: date, frequency: str) -> date:
    """Advance a recurring transaction date by one frequency interval."""
    if frequency == "daily":
        return current + timedelta(days=1)
    if frequency == "weekly":
        return current + timedelta(weeks=1)
    if frequency == "yearly":
        try:
            return current.replace(year=current.year + 1)
        except ValueError:
            # Handle Feb 29 -> Feb 28
            return current.replace(year=current.year + 1, day=28)
    # Default: monthly
    month = current.month + 1
    year = current.year
    if month > 12:
        month = 1
        year += 1
    max_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(current.day, max_day))


def process_due_recurring_transactions(user_id: int, as_of: Optional[date] = None) -> int:
    """Materialize any active recurring rules whose next_due_date <= as_of."""
    ref_date = as_of or date.today()
    rules = RecurringTransaction.query.filter(
        RecurringTransaction.user_id == user_id,
        RecurringTransaction.is_active.is_(True),
        RecurringTransaction.next_due_date <= ref_date,
    ).all()

    created_count = 0
    for rule in rules:
        # Guard against runaway loops if a very old start_date was entered
        safety = 0
        while rule.next_due_date <= ref_date and safety < 120:
            tx = Transaction(
                user_id=user_id,
                category_id=rule.category_id,
                amount=to_decimal(rule.amount),
                type=rule.type,
                description=rule.description or f"Recurring ({rule.frequency})",
                payment_method=rule.payment_method or "Bank Transfer",
                transaction_date=rule.next_due_date,
                is_recurring=True,
                recurring_id=rule.id,
            )
            db.session.add(tx)
            rule.next_due_date = _advance_date(rule.next_due_date, rule.frequency)
            created_count += 1
            safety += 1

    if created_count > 0:
        db.session.commit()
    return created_count


def calculate_financial_summary(
    user_id: int,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> Dict[str, Decimal]:
    """Calculate Total Income, Total Expenses, Available Balance, and Savings %."""
    query = Transaction.query.filter(Transaction.user_id == user_id)
    if start_date:
        query = query.filter(Transaction.transaction_date >= start_date)
    if end_date:
        query = query.filter(Transaction.transaction_date <= end_date)

    transactions = query.all()
    total_income = ZERO
    total_expenses = ZERO

    for tx in transactions:
        amt = to_decimal(tx.amount)
        if tx.type == "income":
            total_income += amt
        elif tx.type == "expense":
            total_expenses += amt

    available_balance = (total_income - total_expenses).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    if total_income > ZERO:
        savings_percentage = ((available_balance / total_income) * HUNDRED).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
    else:
        savings_percentage = ZERO

    return {
        "total_income": total_income.quantize(Decimal("0.01")),
        "total_expenses": total_expenses.quantize(Decimal("0.01")),
        "available_balance": available_balance,
        "savings_percentage": savings_percentage,
        "transaction_count": len(transactions),
    }


def get_monthly_budget_progress(
    user_id: int, month: int, year: int
) -> Dict[str, object]:
    """Return overall and category-wise budget status with 80% warning & >100% alert."""
    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])

    monthly_expenses = Transaction.query.filter(
        Transaction.user_id == user_id,
        Transaction.type == "expense",
        Transaction.transaction_date >= first_day,
        Transaction.transaction_date <= last_day,
    ).all()

    total_month_spent = ZERO
    spent_by_category: Dict[int, Decimal] = defaultdict(lambda: ZERO)
    for tx in monthly_expenses:
        amt = to_decimal(tx.amount)
        total_month_spent += amt
        spent_by_category[tx.category_id] += amt

    budgets = (
        Budget.query.filter_by(user_id=user_id, month=month, year=year)
        .order_by(Budget.category_id.asc())
        .all()
    )

    overall_budget_item = None
    category_items: List[Dict[str, object]] = []
    alerts: List[Dict[str, str]] = []

    for b in budgets:
        limit_amt = to_decimal(b.amount)
        if b.category_id is None:
            spent = total_month_spent
            label = "Monthly Overall Budget"
            color = "#1e3a8a"
            icon = "fa-wallet"
        else:
            spent = spent_by_category.get(b.category_id, ZERO)
            label = b.category.name if b.category else "Category"
            color = b.category.color if b.category else "#1e3a8a"
            icon = b.category.icon if b.category else "fa-tag"

        remaining = (limit_amt - spent).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        pct = (
            ((spent / limit_amt) * HUNDRED).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if limit_amt > ZERO
            else ZERO
        )

        if pct > HUNDRED:
            status = "exceeded"
            badge_class = "danger"
            message = f"{label} exceeded by {abs(remaining):,.2f} ({pct:.1f}% used)."
            alerts.append({"level": "danger", "title": "Budget Exceeded", "message": message})
        elif pct >= Decimal("80.00"):
            status = "warning"
            badge_class = "warning"
            message = f"{label} has reached {pct:.1f}% of its monthly limit."
            alerts.append({"level": "warning", "title": "Budget Warning", "message": message})
        else:
            status = "ok"
            badge_class = "success"

        item = {
            "id": b.id,
            "category_id": b.category_id,
            "label": label,
            "color": color,
            "icon": icon,
            "budget_amount": limit_amt,
            "spent_amount": spent.quantize(Decimal("0.01")),
            "remaining_amount": remaining,
            "percentage": pct,
            "bar_width": min(float(pct), 100.0),
            "status": status,
            "badge_class": badge_class,
        }

        if b.category_id is None:
            overall_budget_item = item
        else:
            category_items.append(item)

    return {
        "overall": overall_budget_item,
        "categories": category_items,
        "alerts": alerts,
        "total_month_spent": total_month_spent.quantize(Decimal("0.01")),
        "spent_by_category": dict(spent_by_category),
    }


def get_dashboard_chart_data(
    user_id: int,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    ref_today: Optional[date] = None,
) -> Dict[str, object]:
    """Build Chart.js datasets for Income vs Expense, Category Pie, Monthly Trend, and Weekly Analysis."""
    today = ref_today or date.today()

    # 1. Filtered transactions for category breakdown
    tx_query = Transaction.query.filter(Transaction.user_id == user_id)
    if start_date:
        tx_query = tx_query.filter(Transaction.transaction_date >= start_date)
    if end_date:
        tx_query = tx_query.filter(Transaction.transaction_date <= end_date)
    filtered_txs = tx_query.all()

    cat_totals: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    cat_colors: Dict[str, str] = {}
    for tx in filtered_txs:
        if tx.type == "expense":
            cat_name = tx.category.name if tx.category else "Other"
            cat_totals[cat_name] += to_decimal(tx.amount)
            cat_colors[cat_name] = tx.category.color if tx.category else "#64748b"

    sorted_cats = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)
    expense_pie = {
        "labels": [k for k, _ in sorted_cats],
        "values": [float(v) for _, v in sorted_cats],
        "colors": [cat_colors[k] for k, _ in sorted_cats],
    }

    # 2. Last 6 months Income vs Expense & Monthly Spending Trend (ending at end_date or today)
    anchor = end_date or today
    months_seq: List[Tuple[int, int]] = []
    y, m = anchor.year, anchor.month
    for _ in range(6):
        months_seq.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months_seq.reverse()

    first_month_start = date(months_seq[0][0], months_seq[0][1], 1)
    last_month_end = date(
        months_seq[-1][0],
        months_seq[-1][1],
        calendar.monthrange(months_seq[-1][0], months_seq[-1][1])[1],
    )

    six_month_txs = Transaction.query.filter(
        Transaction.user_id == user_id,
        Transaction.transaction_date >= first_month_start,
        Transaction.transaction_date <= last_month_end,
    ).all()

    income_by_ym: Dict[Tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
    expense_by_ym: Dict[Tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
    for tx in six_month_txs:
        ym = (tx.transaction_date.year, tx.transaction_date.month)
        if tx.type == "income":
            income_by_ym[ym] += to_decimal(tx.amount)
        else:
            expense_by_ym[ym] += to_decimal(tx.amount)

    month_labels = [f"{calendar.month_abbr[mm]} {yy}" for yy, mm in months_seq]
    income_series = [float(income_by_ym[ym]) for ym in months_seq]
    expense_series = [float(expense_by_ym[ym]) for ym in months_seq]
    savings_series = [
        float((income_by_ym[ym] - expense_by_ym[ym]).quantize(Decimal("0.01")))
        for ym in months_seq
    ]

    # 3. Weekly expense analysis (last 7 days up to anchor)
    week_days = [anchor - timedelta(days=offset) for offset in range(6, -1, -1)]
    week_start = week_days[0]
    week_txs = Transaction.query.filter(
        Transaction.user_id == user_id,
        Transaction.type == "expense",
        Transaction.transaction_date >= week_start,
        Transaction.transaction_date <= anchor,
    ).all()

    expense_by_day: Dict[date, Decimal] = defaultdict(lambda: ZERO)
    for tx in week_txs:
        expense_by_day[tx.transaction_date] += to_decimal(tx.amount)

    weekly_labels = [d.strftime("%a %d") for d in week_days]
    weekly_values = [float(expense_by_day[d]) for d in week_days]

    return {
        "income_vs_expense": {
            "labels": month_labels,
            "income": income_series,
            "expenses": expense_series,
            "savings": savings_series,
        },
        "expense_pie": expense_pie,
        "monthly_trend": {
            "labels": month_labels,
            "expenses": expense_series,
        },
        "weekly_analysis": {
            "labels": weekly_labels,
            "values": weekly_values,
        },
    }


def generate_financial_tips(
    user_id: int,
    summary: Dict[str, Decimal],
    budget_data: Dict[str, object],
    currency_symbol: str = "$",
    today: Optional[date] = None,
) -> List[Dict[str, str]]:
    """Generate actionable financial insights from the user's real spending patterns."""
    tips: List[Dict[str, str]] = []
    ref = today or date.today()

    total_income = summary["total_income"]
    total_expenses = summary["total_expenses"]
    savings_pct = summary["savings_percentage"]

    if total_income > ZERO:
        if savings_pct >= Decimal("20.00"):
            tips.append(
                {
                    "icon": "fa-circle-check",
                    "tone": "success",
                    "text": f"Strong savings rate at {savings_pct:.1f}% for the selected period—above the 20% benchmark.",
                }
            )
        elif savings_pct > ZERO:
            tips.append(
                {
                    "icon": "fa-piggy-bank",
                    "tone": "info",
                    "text": f"Your savings rate is {savings_pct:.1f}%. Aiming for 20% can accelerate your savings goals.",
                }
            )
        else:
            tips.append(
                {
                    "icon": "fa-triangle-exclamation",
                    "tone": "warning",
                    "text": "Expenses match or exceed income in this period. Review discretionary spending categories.",
                }
            )
    elif total_expenses == ZERO:
        tips.append(
            {
                "icon": "fa-lightbulb",
                "tone": "info",
                "text": "Start logging your income and daily expenses to unlock personalized spending insights.",
            }
        )

    # Top expense category insight for current month
    first_day = ref.replace(day=1)
    month_expenses = Transaction.query.filter(
        Transaction.user_id == user_id,
        Transaction.type == "expense",
        Transaction.transaction_date >= first_day,
        Transaction.transaction_date <= ref,
    ).all()
    if month_expenses:
        cat_sum: Dict[str, Decimal] = defaultdict(lambda: ZERO)
        month_total = ZERO
        for tx in month_expenses:
            amt = to_decimal(tx.amount)
            name = tx.category.name if tx.category else "Other"
            cat_sum[name] += amt
            month_total += amt
        top_cat, top_val = max(cat_sum.items(), key=lambda x: x[1])
        if month_total > ZERO:
            share = ((top_val / month_total) * HUNDRED).quantize(Decimal("0.1"))
            tips.append(
                {
                    "icon": "fa-chart-pie",
                    "tone": "primary",
                    "text": f"{top_cat} is your highest expense this month at {currency_symbol}{top_val:,.2f} ({share}% of monthly spend).",
                }
            )

    if budget_data.get("alerts"):
        tips.append(
            {
                "icon": "fa-bell",
                "tone": "warning",
                "text": f"You have {len(budget_data['alerts'])} active budget alert(s) this month. Check your Budgets page for details.",
            }
        )

    return tips[:4]


def get_report_analytics(
    user_id: int,
    period: str = "monthly",
    start_str: Optional[str] = None,
    end_str: Optional[str] = None,
    today: Optional[date] = None,
) -> Dict[str, object]:
    """Generate structured analytics for daily, weekly, monthly, yearly, or custom reports."""
    ref = today or date.today()
    period = (period or "monthly").strip().lower()

    if period == "daily":
        start_d = ref - timedelta(days=13)
        end_d = ref
    elif period == "weekly":
        start_d = ref - timedelta(weeks=7, days=ref.weekday())
        end_d = ref
    elif period == "yearly":
        start_d = date(ref.year - 2, 1, 1)
        end_d = ref
    elif period == "custom":
        start_d = _parse_date(start_str) or date(ref.year, ref.month, 1)
        end_d = _parse_date(end_str) or ref
        if start_d > end_d:
            start_d, end_d = end_d, start_d
    else:
        # monthly (last 12 months)
        period = "monthly"
        m = ref.month - 11
        y = ref.year
        if m <= 0:
            m += 12
            y -= 1
        start_d = date(y, m, 1)
        end_d = ref

    transactions = (
        Transaction.query.filter(
            Transaction.user_id == user_id,
            Transaction.transaction_date >= start_d,
            Transaction.transaction_date <= end_d,
        )
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .all()
    )

    summary = calculate_financial_summary(user_id, start_d, end_d)

    # Category-wise spending breakdown
    expense_by_cat: Dict[str, Dict[str, object]] = {}
    income_by_cat: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    for tx in transactions:
        amt = to_decimal(tx.amount)
        cat_name = tx.category.name if tx.category else "Other"
        cat_color = tx.category.color if tx.category else "#64748b"
        if tx.type == "expense":
            if cat_name not in expense_by_cat:
                expense_by_cat[cat_name] = {"amount": ZERO, "color": cat_color, "count": 0}
            expense_by_cat[cat_name]["amount"] += amt
            expense_by_cat[cat_name]["count"] += 1
        else:
            income_by_cat[cat_name] += amt

    total_exp = summary["total_expenses"]
    category_breakdown = []
    for name, info in sorted(
        expense_by_cat.items(), key=lambda x: x[1]["amount"], reverse=True
    ):
        pct = (
            ((info["amount"] / total_exp) * HUNDRED).quantize(Decimal("0.1"))
            if total_exp > ZERO
            else ZERO
        )
        category_breakdown.append(
            {
                "name": name,
                "amount": info["amount"].quantize(Decimal("0.01")),
                "color": info["color"],
                "count": info["count"],
                "percentage": pct,
            }
        )

    # Time-series buckets
    bucket_income: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    bucket_expense: Dict[str, Decimal] = defaultdict(lambda: ZERO)
    bucket_keys: List[str] = []

    if period == "daily":
        cur = start_d
        while cur <= end_d:
            k = cur.strftime("%b %d")
            bucket_keys.append(k)
            cur += timedelta(days=1)
        for tx in transactions:
            k = tx.transaction_date.strftime("%b %d")
            if tx.type == "income":
                bucket_income[k] += to_decimal(tx.amount)
            else:
                bucket_expense[k] += to_decimal(tx.amount)
    elif period == "weekly":
        cur = start_d - timedelta(days=start_d.weekday())
        while cur <= end_d:
            k = f"Wk {cur.strftime('%b %d')}"
            if k not in bucket_keys:
                bucket_keys.append(k)
            cur += timedelta(weeks=1)
        for tx in transactions:
            wk_start = tx.transaction_date - timedelta(days=tx.transaction_date.weekday())
            k = f"Wk {wk_start.strftime('%b %d')}"
            if tx.type == "income":
                bucket_income[k] += to_decimal(tx.amount)
            else:
                bucket_expense[k] += to_decimal(tx.amount)
    elif period == "yearly":
        for yr in range(start_d.year, end_d.year + 1):
            bucket_keys.append(str(yr))
        for tx in transactions:
            k = str(tx.transaction_date.year)
            if tx.type == "income":
                bucket_income[k] += to_decimal(tx.amount)
            else:
                bucket_expense[k] += to_decimal(tx.amount)
    else:
        # monthly or custom grouped by Month-Year
        cur = start_d.replace(day=1)
        end_m = end_d.replace(day=1)
        while cur <= end_m:
            k = cur.strftime("%b %Y")
            bucket_keys.append(k)
            nxt_m = cur.month + 1
            nxt_y = cur.year
            if nxt_m > 12:
                nxt_m = 1
                nxt_y += 1
            cur = date(nxt_y, nxt_m, 1)
        for tx in transactions:
            k = tx.transaction_date.strftime("%b %Y")
            if tx.type == "income":
                bucket_income[k] += to_decimal(tx.amount)
            else:
                bucket_expense[k] += to_decimal(tx.amount)

    series_income = [float(bucket_income[k]) for k in bucket_keys]
    series_expense = [float(bucket_expense[k]) for k in bucket_keys]
    series_savings = [
        float((bucket_income[k] - bucket_expense[k]).quantize(Decimal("0.01")))
        for k in bucket_keys
    ]

    return {
        "period": period,
        "start_date": start_d,
        "end_date": end_d,
        "summary": summary,
        "transactions": transactions,
        "category_breakdown": category_breakdown,
        "charts": {
            "labels": bucket_keys,
            "income": series_income,
            "expenses": series_expense,
            "savings": series_savings,
            "cat_labels": [c["name"] for c in category_breakdown],
            "cat_values": [float(c["amount"]) for c in category_breakdown],
            "cat_colors": [c["color"] for c in category_breakdown],
        },
    }


def export_transactions_csv(transactions: List[Transaction]) -> str:
    """Serialize a list of Transaction objects into a CSV string."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        ["Date", "Type", "Category", "Amount", "Payment Method", "Description", "Recurring"]
    )
    for tx in transactions:
        writer.writerow(
            [
                tx.transaction_date.isoformat(),
                tx.type.capitalize(),
                tx.category.name if tx.category else "",
                f"{to_decimal(tx.amount):.2f}",
                tx.payment_method or "",
                tx.description or "",
                "Yes" if tx.is_recurring else "No",
            ]
        )
    return output.getvalue()


def save_receipt_image(file_storage, upload_folder: str, allowed_exts: set) -> Optional[str]:
    """Validate and safely store an uploaded receipt image using a UUID filename."""
    if not file_storage or not file_storage.filename:
        return None

    clean_name = secure_filename(file_storage.filename)
    if "." not in clean_name:
        raise ValueError("Invalid receipt file name.")
    ext = clean_name.rsplit(".", 1)[1].lower()
    if ext not in allowed_exts:
        raise ValueError("Unsupported image format. Allowed: PNG, JPG, JPEG, GIF, WEBP.")

    # Verify the stream is a real image using Pillow
    stream = file_storage.stream
    pos = stream.tell()
    try:
        with Image.open(stream) as img:
            img.verify()
    except (UnidentifiedImageError, Exception) as exc:
        raise ValueError("Uploaded file is not a valid image.") from exc
    finally:
        stream.seek(pos)

    os.makedirs(upload_folder, exist_ok=True)
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    dest = os.path.join(upload_folder, unique_name)
    file_storage.save(dest)
    return unique_name


def delete_receipt_file(filename: Optional[str], upload_folder: str) -> None:
    """Remove an obsolete receipt image safely."""
    if not filename:
        return
    safe_name = os.path.basename(filename)
    target = os.path.join(upload_folder, safe_name)
    if os.path.isfile(target):
        try:
            os.remove(target)
        except OSError:
            pass
