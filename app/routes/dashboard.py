from datetime import date, timedelta
from decimal import Decimal
from flask import Blueprint, jsonify, render_template, request
from flask_login import current_user, login_required

from app.models import RecurringTransaction, SavingsGoal, Transaction
from app.services.finance import (
    calculate_financial_summary,
    generate_financial_tips,
    get_dashboard_chart_data,
    get_monthly_budget_progress,
    process_due_recurring_transactions,
    resolve_date_range,
)

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/dashboard")
@login_required
def index():
    # Materialize any due recurring income/expense entries
    created_recurring = process_due_recurring_transactions(current_user.id)

    preset = request.args.get("preset", "this_month")
    start_str = request.args.get("start_date", "")
    end_str = request.args.get("end_date", "")
    start_date, end_date, active_preset = resolve_date_range(
        preset=preset, start_str=start_str, end_str=end_str
    )

    summary = calculate_financial_summary(
        current_user.id, start_date=start_date, end_date=end_date
    )

    today = date.today()
    # Always compute current month savings & budgets for the monthly widgets
    month_start = today.replace(day=1)
    monthly_summary = calculate_financial_summary(
        current_user.id, start_date=month_start, end_date=today
    )
    budget_data = get_monthly_budget_progress(current_user.id, today.month, today.year)

    recent_query = Transaction.query.filter_by(user_id=current_user.id)
    if start_date:
        recent_query = recent_query.filter(Transaction.transaction_date >= start_date)
    if end_date:
        recent_query = recent_query.filter(Transaction.transaction_date <= end_date)
    recent_transactions = (
        recent_query.order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .limit(8)
        .all()
    )

    savings_goals = (
        SavingsGoal.query.filter_by(user_id=current_user.id)
        .order_by(SavingsGoal.created_at.desc())
        .limit(4)
        .all()
    )

    chart_data = get_dashboard_chart_data(
        current_user.id, start_date=start_date, end_date=end_date, ref_today=today
    )

    upcoming_recurring = RecurringTransaction.query.filter(
        RecurringTransaction.user_id == current_user.id,
        RecurringTransaction.is_active.is_(True),
        RecurringTransaction.next_due_date <= today + timedelta(days=7),
    ).order_by(RecurringTransaction.next_due_date.asc()).all()

    notifications = list(budget_data.get("alerts", []))
    if created_recurring > 0:
        notifications.insert(
            0,
            {
                "level": "info",
                "title": "Recurring Transactions Posted",
                "message": f"{created_recurring} scheduled recurring transaction(s) were automatically recorded.",
            },
        )
    for rec in upcoming_recurring:
        notifications.append(
            {
                "level": "info",
                "title": "Upcoming Recurring Item",
                "message": f"{rec.category.name if rec.category else rec.type.capitalize()} ({current_user.currency_symbol}{Decimal(rec.amount):,.2f}) due on {rec.next_due_date.strftime('%b %d, %Y')}.",
            }
        )

    tips = generate_financial_tips(
        current_user.id,
        summary=summary,
        budget_data=budget_data,
        currency_symbol=current_user.currency_symbol,
        today=today,
    )

    return render_template(
        "dashboard.html",
        summary=summary,
        monthly_summary=monthly_summary,
        budget_data=budget_data,
        recent_transactions=recent_transactions,
        savings_goals=savings_goals,
        chart_data=chart_data,
        notifications=notifications,
        tips=tips,
        active_preset=active_preset,
        start_date=start_date.isoformat() if start_date else "",
        end_date=end_date.isoformat() if end_date else "",
    )


@dashboard_bp.route("/api/dashboard/charts")
@login_required
def chart_data_api():
    preset = request.args.get("preset", "this_month")
    start_str = request.args.get("start_date", "")
    end_str = request.args.get("end_date", "")
    start_date, end_date, _ = resolve_date_range(
        preset=preset, start_str=start_str, end_str=end_str
    )
    data = get_dashboard_chart_data(
        current_user.id, start_date=start_date, end_date=end_date
    )
    return jsonify(data)
