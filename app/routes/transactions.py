from datetime import date
from decimal import Decimal, InvalidOperation
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.forms import RecurringTransactionForm, TransactionForm
from app.models import Category, RecurringTransaction, Transaction
from app.services.finance import (
    _advance_date,
    calculate_financial_summary,
    delete_receipt_file,
    process_due_recurring_transactions,
    save_receipt_image,
    to_decimal,
)

transactions_bp = Blueprint("transactions", __name__)


def _parse_date_param(val: str):
    if not val:
        return None
    try:
        return date.fromisoformat(val.strip())
    except ValueError:
        return None


def _parse_decimal_param(val: str):
    if not val:
        return None
    try:
        return Decimal(val.strip())
    except InvalidOperation:
        return None


def _populate_category_choices(form, tx_type: str = None):
    cats = (
        Category.query.filter_by(user_id=current_user.id)
        .order_by(Category.type.asc(), Category.name.asc())
        .all()
    )
    if tx_type in ("income", "expense"):
        filtered = [c for c in cats if c.type == tx_type]
    else:
        filtered = cats
    form.category_id.choices = [(c.id, f"{c.name} ({c.type.capitalize()})") for c in filtered]
    return cats


def _build_filtered_query(forced_type: str = None):
    tx_type = forced_type or request.args.get("type", "").strip().lower()
    search = request.args.get("q", "").strip()
    cat_id = request.args.get("category_id", "").strip()
    start_d = _parse_date_param(request.args.get("start_date", ""))
    end_d = _parse_date_param(request.args.get("end_date", ""))
    min_amt = _parse_decimal_param(request.args.get("min_amount", ""))
    max_amt = _parse_decimal_param(request.args.get("max_amount", ""))
    sort = request.args.get("sort", "date_desc").strip()

    query = Transaction.query.join(Category).filter(Transaction.user_id == current_user.id)

    if tx_type in ("income", "expense"):
        query = query.filter(Transaction.type == tx_type)
    if cat_id.isdigit():
        query = query.filter(Transaction.category_id == int(cat_id))
    if start_d:
        query = query.filter(Transaction.transaction_date >= start_d)
    if end_d:
        query = query.filter(Transaction.transaction_date <= end_d)
    if min_amt is not None:
        query = query.filter(Transaction.amount >= min_amt)
    if max_amt is not None:
        query = query.filter(Transaction.amount <= max_amt)
    if search:
        like_term = f"%{search}%"
        query = query.filter(
            or_(
                Transaction.description.ilike(like_term),
                Transaction.payment_method.ilike(like_term),
                Category.name.ilike(like_term),
            )
        )

    sort_map = {
        "date_desc": (Transaction.transaction_date.desc(), Transaction.id.desc()),
        "date_asc": (Transaction.transaction_date.asc(), Transaction.id.asc()),
        "amount_desc": (Transaction.amount.desc(), Transaction.id.desc()),
        "amount_asc": (Transaction.amount.asc(), Transaction.id.asc()),
    }
    order_cols = sort_map.get(sort, sort_map["date_desc"])
    query = query.order_by(*order_cols)

    filters = {
        "type": tx_type,
        "q": search,
        "category_id": cat_id,
        "start_date": start_d.isoformat() if start_d else "",
        "end_date": end_d.isoformat() if end_d else "",
        "min_amount": str(min_amt) if min_amt is not None else "",
        "max_amount": str(max_amt) if max_amt is not None else "",
        "sort": sort,
    }
    return query, filters


@transactions_bp.route("/transactions")
@login_required
def list_transactions():
    process_due_recurring_transactions(current_user.id)
    page = request.args.get("page", 1, type=int)
    query, filters = _build_filtered_query()
    pagination = query.paginate(page=page, per_page=10, error_out=False)

    categories = (
        Category.query.filter_by(user_id=current_user.id)
        .order_by(Category.type.asc(), Category.name.asc())
        .all()
    )
    summary = calculate_financial_summary(current_user.id)

    return render_template(
        "transactions.html",
        mode="all",
        page_title="Transaction History",
        pagination=pagination,
        transactions=pagination.items,
        categories=categories,
        filters=filters,
        summary=summary,
    )


@transactions_bp.route("/income")
@login_required
def list_income():
    process_due_recurring_transactions(current_user.id)
    page = request.args.get("page", 1, type=int)
    query, filters = _build_filtered_query(forced_type="income")
    pagination = query.paginate(page=page, per_page=10, error_out=False)

    categories = (
        Category.query.filter_by(user_id=current_user.id, type="income")
        .order_by(Category.name.asc())
        .all()
    )
    summary = calculate_financial_summary(current_user.id)

    today = date.today()
    month_summary = calculate_financial_summary(
        current_user.id, start_date=today.replace(day=1), end_date=today
    )

    return render_template(
        "transactions.html",
        mode="income",
        page_title="Income Management",
        pagination=pagination,
        transactions=pagination.items,
        categories=categories,
        filters=filters,
        summary=summary,
        month_summary=month_summary,
    )


@transactions_bp.route("/expenses")
@login_required
def list_expenses():
    process_due_recurring_transactions(current_user.id)
    page = request.args.get("page", 1, type=int)
    query, filters = _build_filtered_query(forced_type="expense")
    pagination = query.paginate(page=page, per_page=10, error_out=False)

    categories = (
        Category.query.filter_by(user_id=current_user.id, type="expense")
        .order_by(Category.name.asc())
        .all()
    )
    summary = calculate_financial_summary(current_user.id)

    today = date.today()
    month_summary = calculate_financial_summary(
        current_user.id, start_date=today.replace(day=1), end_date=today
    )

    return render_template(
        "transactions.html",
        mode="expense",
        page_title="Expense Management",
        pagination=pagination,
        transactions=pagination.items,
        categories=categories,
        filters=filters,
        summary=summary,
        month_summary=month_summary,
    )


@transactions_bp.route("/transactions/add", methods=["GET", "POST"])
@login_required
def add_transaction():
    requested_type = request.args.get("type", "expense").lower()
    if requested_type not in ("income", "expense"):
        requested_type = "expense"

    form = TransactionForm()
    if request.method == "GET":
        form.type.data = requested_type
        form.transaction_date.data = date.today()

    # Load all categories for validation, and pass grouped list for dynamic JS dropdown
    all_cats = _populate_category_choices(form)

    if form.validate_on_submit():
        chosen_type = form.type.data
        cat = Category.query.filter_by(
            id=form.category_id.data, user_id=current_user.id
        ).first()
        if not cat or cat.type != chosen_type:
            flash("Please select a valid category matching the transaction type.", "danger")
            return render_template(
                "add_transaction.html",
                form=form,
                all_categories=all_cats,
                is_edit=False,
            )

        receipt_name = None
        if form.receipt.data and form.receipt.data.filename:
            try:
                receipt_name = save_receipt_image(
                    form.receipt.data,
                    current_app.config["UPLOAD_FOLDER"],
                    current_app.config["ALLOWED_RECEIPT_EXTENSIONS"],
                )
            except ValueError as err:
                flash(str(err), "danger")
                return render_template(
                    "add_transaction.html",
                    form=form,
                    all_categories=all_cats,
                    is_edit=False,
                )

        recurring_rule = None
        if form.make_recurring.data:
            freq = form.frequency.data or "monthly"
            next_due = _advance_date(form.transaction_date.data, freq)
            recurring_rule = RecurringTransaction(
                user_id=current_user.id,
                category_id=cat.id,
                amount=to_decimal(form.amount.data),
                type=chosen_type,
                description=(form.description.data or "").strip(),
                payment_method=form.payment_method.data or "Bank Transfer",
                frequency=freq,
                start_date=form.transaction_date.data,
                next_due_date=next_due,
                is_active=True,
            )
            db.session.add(recurring_rule)
            db.session.flush()

        tx = Transaction(
            user_id=current_user.id,
            category_id=cat.id,
            amount=to_decimal(form.amount.data),
            type=chosen_type,
            description=(form.description.data or "").strip(),
            payment_method=form.payment_method.data or "Cash",
            transaction_date=form.transaction_date.data,
            receipt_filename=receipt_name,
            is_recurring=bool(recurring_rule),
            recurring_id=recurring_rule.id if recurring_rule else None,
        )
        db.session.add(tx)
        db.session.commit()

        flash(f"{chosen_type.capitalize()} record added successfully.", "success")
        if chosen_type == "income":
            return redirect(url_for("transactions.list_income"))
        return redirect(url_for("transactions.list_expenses"))

    return render_template(
        "add_transaction.html",
        form=form,
        all_categories=all_cats,
        is_edit=False,
    )


@transactions_bp.route("/transactions/<int:tx_id>/edit", methods=["GET", "POST"])
@login_required
def edit_transaction(tx_id: int):
    tx = Transaction.query.filter_by(id=tx_id, user_id=current_user.id).first_or_404()
    form = TransactionForm(obj=tx)
    all_cats = _populate_category_choices(form)

    if form.validate_on_submit():
        chosen_type = form.type.data
        cat = Category.query.filter_by(
            id=form.category_id.data, user_id=current_user.id
        ).first()
        if not cat or cat.type != chosen_type:
            flash("Please select a valid category matching the transaction type.", "danger")
            return render_template(
                "add_transaction.html",
                form=form,
                all_categories=all_cats,
                is_edit=True,
                transaction=tx,
            )

        if form.receipt.data and form.receipt.data.filename:
            try:
                new_receipt = save_receipt_image(
                    form.receipt.data,
                    current_app.config["UPLOAD_FOLDER"],
                    current_app.config["ALLOWED_RECEIPT_EXTENSIONS"],
                )
                delete_receipt_file(
                    tx.receipt_filename, current_app.config["UPLOAD_FOLDER"]
                )
                tx.receipt_filename = new_receipt
            except ValueError as err:
                flash(str(err), "danger")
                return render_template(
                    "add_transaction.html",
                    form=form,
                    all_categories=all_cats,
                    is_edit=True,
                    transaction=tx,
                )

        tx.type = chosen_type
        tx.category_id = cat.id
        tx.amount = to_decimal(form.amount.data)
        tx.transaction_date = form.transaction_date.data
        tx.payment_method = form.payment_method.data or "Cash"
        tx.description = (form.description.data or "").strip()
        db.session.commit()

        flash("Transaction updated successfully.", "success")
        return redirect(url_for("transactions.list_transactions"))

    return render_template(
        "add_transaction.html",
        form=form,
        all_categories=all_cats,
        is_edit=True,
        transaction=tx,
    )


@transactions_bp.route("/transactions/<int:tx_id>/delete", methods=["POST"])
@login_required
def delete_transaction(tx_id: int):
    tx = Transaction.query.filter_by(id=tx_id, user_id=current_user.id).first_or_404()
    tx_type = tx.type
    delete_receipt_file(tx.receipt_filename, current_app.config["UPLOAD_FOLDER"])
    db.session.delete(tx)
    db.session.commit()
    flash("Transaction deleted successfully.", "info")

    next_page = request.form.get("next") or request.referrer
    if next_page and "/income" in next_page:
        return redirect(url_for("transactions.list_income"))
    if next_page and "/expenses" in next_page:
        return redirect(url_for("transactions.list_expenses"))
    if tx_type == "income" and not next_page:
        return redirect(url_for("transactions.list_income"))
    return redirect(url_for("transactions.list_transactions"))


@transactions_bp.route("/transactions/<int:tx_id>/receipt")
@login_required
def view_receipt(tx_id: int):
    tx = Transaction.query.filter_by(id=tx_id, user_id=current_user.id).first_or_404()
    if not tx.receipt_filename:
        abort(404)
    return send_from_directory(
        current_app.config["UPLOAD_FOLDER"], tx.receipt_filename
    )


@transactions_bp.route("/recurring", methods=["GET", "POST"])
@login_required
def manage_recurring():
    process_due_recurring_transactions(current_user.id)
    form = RecurringTransactionForm()
    all_cats = _populate_category_choices(form)

    if form.validate_on_submit():
        cat = Category.query.filter_by(
            id=form.category_id.data, user_id=current_user.id
        ).first()
        if not cat or cat.type != form.type.data:
            flash("Selected category does not match the transaction type.", "danger")
        else:
            rule = RecurringTransaction(
                user_id=current_user.id,
                category_id=cat.id,
                amount=to_decimal(form.amount.data),
                type=form.type.data,
                frequency=form.frequency.data,
                start_date=form.start_date.data,
                next_due_date=form.start_date.data,
                payment_method=form.payment_method.data or "Bank Transfer",
                description=(form.description.data or "").strip(),
                is_active=True,
            )
            db.session.add(rule)
            db.session.commit()
            process_due_recurring_transactions(current_user.id)
            flash("Recurring transaction rule saved.", "success")
            return redirect(url_for("transactions.manage_recurring"))

    rules = (
        RecurringTransaction.query.filter_by(user_id=current_user.id)
        .order_by(RecurringTransaction.is_active.desc(), RecurringTransaction.next_due_date.asc())
        .all()
    )
    return render_template(
        "recurring.html",
        form=form,
        rules=rules,
        all_categories=all_cats,
    )


@transactions_bp.route("/recurring/<int:rule_id>/toggle", methods=["POST"])
@login_required
def toggle_recurring(rule_id: int):
    rule = RecurringTransaction.query.filter_by(
        id=rule_id, user_id=current_user.id
    ).first_or_404()
    rule.is_active = not rule.is_active
    db.session.commit()
    state = "resumed" if rule.is_active else "paused"
    flash(f"Recurring rule {state}.", "info")
    return redirect(url_for("transactions.manage_recurring"))


@transactions_bp.route("/recurring/<int:rule_id>/delete", methods=["POST"])
@login_required
def delete_recurring(rule_id: int):
    rule = RecurringTransaction.query.filter_by(
        id=rule_id, user_id=current_user.id
    ).first_or_404()
    db.session.delete(rule)
    db.session.commit()
    flash("Recurring rule deleted.", "info")
    return redirect(url_for("transactions.manage_recurring"))
