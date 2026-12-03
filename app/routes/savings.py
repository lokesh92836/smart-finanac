from datetime import date
from decimal import Decimal
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.forms import SavingsContributionForm, SavingsGoalForm
from app.models import SavingsGoal
from app.services.finance import ZERO, to_decimal

savings_bp = Blueprint("savings", __name__)


@savings_bp.route("/savings", methods=["GET", "POST"])
@login_required
def index():
    form = SavingsGoalForm()
    contrib_form = SavingsContributionForm()

    if form.validate_on_submit():
        goal = SavingsGoal(
            user_id=current_user.id,
            title=form.title.data.strip(),
            target_amount=to_decimal(form.target_amount.data),
            saved_amount=to_decimal(form.saved_amount.data or ZERO),
            target_date=form.target_date.data,
        )
        db.session.add(goal)
        db.session.commit()
        flash(f"Savings goal '{goal.title}' created!", "success")
        return redirect(url_for("savings.index"))

    goals = (
        SavingsGoal.query.filter_by(user_id=current_user.id)
        .order_by(SavingsGoal.created_at.desc())
        .all()
    )

    total_target = sum((g.decimal_target for g in goals), ZERO)
    total_saved = sum((g.decimal_saved for g in goals), ZERO)
    completed_count = sum(1 for g in goals if g.decimal_saved >= g.decimal_target)
    overall_pct = (
        ((total_saved / total_target) * Decimal("100.00")).quantize(Decimal("0.01"))
        if total_target > ZERO
        else ZERO
    )

    return render_template(
        "savings.html",
        form=form,
        contrib_form=contrib_form,
        goals=goals,
        total_target=total_target,
        total_saved=total_saved,
        completed_count=completed_count,
        overall_pct=min(overall_pct, Decimal("100.00")),
        today=date.today(),
    )


@savings_bp.route("/savings/<int:goal_id>/edit", methods=["POST"])
@login_required
def edit_goal(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    form = SavingsGoalForm()
    if form.validate_on_submit():
        goal.title = form.title.data.strip()
        goal.target_amount = to_decimal(form.target_amount.data)
        goal.saved_amount = to_decimal(form.saved_amount.data or ZERO)
        goal.target_date = form.target_date.data
        db.session.commit()
        flash(f"Savings goal '{goal.title}' updated.", "success")
    else:
        for errs in form.errors.values():
            for err in errs:
                flash(err, "danger")
    return redirect(url_for("savings.index"))


@savings_bp.route("/savings/<int:goal_id>/contribute", methods=["POST"])
@login_required
def contribute_goal(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    form = SavingsContributionForm()
    if form.validate_on_submit():
        added = to_decimal(form.amount.data)
        goal.saved_amount = (goal.decimal_saved + added).quantize(Decimal("0.01"))
        db.session.commit()
        flash(
            f"Added {current_user.currency_symbol}{added:,.2f} to '{goal.title}'.",
            "success",
        )
    else:
        for errs in form.errors.values():
            for err in errs:
                flash(err, "danger")
    return redirect(url_for("savings.index"))


@savings_bp.route("/savings/<int:goal_id>/delete", methods=["POST"])
@login_required
def delete_goal(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    title = goal.title
    db.session.delete(goal)
    db.session.commit()
    flash(f"Savings goal '{title}' deleted.", "info")
    return redirect(url_for("savings.index"))
