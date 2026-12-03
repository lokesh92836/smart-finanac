from urllib.parse import urlparse
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.extensions import db
from app.forms import (
    CategoryForm,
    ChangePasswordForm,
    LoginForm,
    ProfileForm,
    RegisterForm,
)
from app.models import Category, Transaction, User

auth_bp = Blueprint("auth", __name__)


def _is_safe_redirect(target: str) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == "" and target.startswith("/")


@auth_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))
    return redirect(url_for("auth.login"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        existing = User.query.filter_by(email=email).first()
        if existing:
            flash("An account with this email already exists. Please sign in.", "danger")
            return render_template("register.html", form=form)

        user = User(name=form.name.data.strip(), email=email)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()

        user.seed_default_categories()
        flash("Account created successfully! Please sign in to continue.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(form.password.data):
            login_user(user, remember=form.remember_me.data)
            user.seed_default_categories()
            flash(f"Welcome back, {user.name}!", "success")
            next_page = request.args.get("next")
            if next_page and _is_safe_redirect(next_page):
                return redirect(next_page)
            return redirect(url_for("dashboard.index"))

        flash("Invalid email address or password.", "danger")

    return render_template("login.html", form=form)


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    profile_form = ProfileForm(obj=current_user)
    password_form = ChangePasswordForm()
    category_form = CategoryForm()

    if profile_form.submit.data and profile_form.validate_on_submit():
        new_email = profile_form.email.data.strip().lower()
        conflict = User.query.filter(
            User.email == new_email, User.id != current_user.id
        ).first()
        if conflict:
            flash("That email address is already used by another account.", "danger")
        else:
            current_user.name = profile_form.name.data.strip()
            current_user.email = new_email
            current_user.currency = profile_form.currency.data
            current_user.theme_preference = profile_form.theme_preference.data
            db.session.commit()
            flash("Profile settings updated successfully.", "success")
            return redirect(url_for("auth.profile"))

    categories = (
        Category.query.filter_by(user_id=current_user.id)
        .order_by(Category.type.asc(), Category.name.asc())
        .all()
    )

    return render_template(
        "profile.html",
        profile_form=profile_form,
        password_form=password_form,
        category_form=category_form,
        categories=categories,
    )


@auth_bp.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    password_form = ChangePasswordForm()
    if password_form.validate_on_submit():
        if not current_user.check_password(password_form.current_password.data):
            flash("Current password is incorrect.", "danger")
        else:
            current_user.set_password(password_form.new_password.data)
            db.session.commit()
            flash("Password updated successfully.", "success")
    else:
        for errs in password_form.errors.values():
            for err in errs:
                flash(err, "danger")
    return redirect(url_for("auth.profile"))


@auth_bp.route("/profile/theme", methods=["POST"])
@login_required
def toggle_theme():
    data = request.get_json(silent=True) or {}
    theme = data.get("theme", "light")
    if theme not in ("light", "dark"):
        return jsonify({"error": "Invalid theme"}), 400
    current_user.theme_preference = theme
    db.session.commit()
    return jsonify({"status": "ok", "theme": theme})


@auth_bp.route("/categories/add", methods=["POST"])
@login_required
def add_category():
    form = CategoryForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        cat_type = form.type.data
        color = (form.color.data or "#1e3a8a").strip()
        if not color.startswith("#") or len(color) not in (4, 7):
            color = "#1e3a8a"

        dup = Category.query.filter(
            Category.user_id == current_user.id,
            db.func.lower(Category.name) == name.lower(),
            Category.type == cat_type,
        ).first()
        if dup:
            flash(f"Category '{name}' ({cat_type}) already exists.", "warning")
        else:
            icon = "fa-circle-dollar-to-slot" if cat_type == "income" else "fa-tag"
            cat = Category(
                user_id=current_user.id,
                name=name,
                type=cat_type,
                color=color,
                icon=icon,
                is_default=False,
            )
            db.session.add(cat)
            db.session.commit()
            flash(f"Custom category '{name}' added.", "success")
    else:
        for errs in form.errors.values():
            for err in errs:
                flash(err, "danger")
    return redirect(url_for("auth.profile"))


@auth_bp.route("/categories/<int:category_id>/delete", methods=["POST"])
@login_required
def delete_category(category_id: int):
    cat = Category.query.filter_by(id=category_id, user_id=current_user.id).first_or_404()
    if cat.is_default:
        flash("Default categories cannot be deleted.", "warning")
        return redirect(url_for("auth.profile"))

    in_use = Transaction.query.filter_by(
        user_id=current_user.id, category_id=cat.id
    ).first()
    if in_use:
        flash(
            f"Cannot delete '{cat.name}' because existing transactions reference it.",
            "danger",
        )
        return redirect(url_for("auth.profile"))

    db.session.delete(cat)
    db.session.commit()
    flash(f"Category '{cat.name}' deleted.", "info")
    return redirect(url_for("auth.profile"))
