import calendar
from datetime import date
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.forms import BudgetForm
from app.models import Budget, Category
from app.services.finance import get_monthly_budget_progress, to_decimal

budgets_bp = Blueprint("budgets", __name__)


@budgets_bp.route("/budgets", methods=["GET", "POST"])
@login_required
def index():
    today = date.today()
    month = request.args.get("month", today.month, type=int)
    year = request.args.get("year", today.year, type=int)
    if month < 1 or month > 12:
        month = today.month
    if year < 2000 or year > 2100:
        year = today.year

    expense_categories = (
        Category.query.filter_by(user_id=current_user.id, type="expense")
        .order_by(Category.name.asc())
        .all()
    )

    form = BudgetForm()
    form.category_id.choices = [(0, "Monthly Overall Budget")] + [
        (c.id, c.name) for c in expense_categories
    ]
    if request.method == "GET":
        form.month.data = month
        form.year.data = year

    if form.validate_on_submit():
        selected_cat_id = None if form.category_id.data == 0 else form.category_id.data
        target_month = form.month.data
        target_year = form.year.data
        limit_amount = to_decimal(form.amount.data)

        if selected_cat_id is not None:
            cat = Category.query.filter_by(
                id=selected_cat_id, user_id=current_user.id, type="expense"
            ).first()
            if not cat:
                flash("Invalid expense category selected.", "danger")
                return redirect(url_for("budgets.index", month=target_month, year=target_year))

        existing = Budget.query.filter(
            Budget.user_id == current_user.id,
            Budget.month == target_month,
            Budget.year == target_year,
            Budget.category_id.is_(None)
            if selected_cat_id is None
            else Budget.category_id == selected_cat_id,
        ).first()

        if existing:
            existing.amount = limit_amount
            flash("Monthly budget updated successfully.", "success")
        else:
            budget = Budget(
                user_id=current_user.id,
                category_id=selected_cat_id,
                amount=limit_amount,
                month=target_month,
                year=target_year,
            )
            db.session.add(budget)
            flash("Monthly budget created successfully.", "success")

        db.session.commit()
        return redirect(url_for("budgets.index", month=target_month, year=target_year))

    budget_data = get_monthly_budget_progress(current_user.id, month, year)
    month_names = [(i, calendar.month_name[i]) for i in range(1, 13)]
    years = list(range(today.year - 2, today.year + 3))

    return render_template(
        "budgets.html",
        form=form,
        budget_data=budget_data,
        selected_month=month,
        selected_year=year,
        selected_month_name=calendar.month_name[month],
        month_names=month_names,
        years=years,
    )


@budgets_bp.route("/budgets/<int:budget_id>/delete", methods=["POST"])
@login_required
def delete_budget(budget_id: int):
    budget = Budget.query.filter_by(id=budget_id, user_id=current_user.id).first_or_404()
    m, y = budget.month, budget.year
    db.session.delete(budget)
    db.session.commit()
    flash("Budget removed.", "info")
    return redirect(url_for("budgets.index", month=m, year=y))
