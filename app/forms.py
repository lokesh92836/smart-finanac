from datetime import date
from decimal import Decimal
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import (
    BooleanField,
    DateField,
    DecimalField,
    EmailField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)

from app.models import CURRENCY_SYMBOLS, PAYMENT_METHODS


class RegisterForm(FlaskForm):
    name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120, message="Name must be between 2 and 120 characters."),
        ],
    )
    email = EmailField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
            Length(max=255),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, max=128, message="Password must be at least 8 characters long."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
    )
    submit = SubmitField("Create Account")


class LoginForm(FlaskForm):
    email = EmailField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
        ],
    )
    password = PasswordField(
        "Password",
        validators=[DataRequired(message="Password is required.")],
    )
    remember_me = BooleanField("Keep me signed in")
    submit = SubmitField("Sign In")


class ProfileForm(FlaskForm):
    name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=120),
        ],
    )
    email = EmailField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
            Length(max=255),
        ],
    )
    currency = SelectField(
        "Preferred Currency",
        choices=[(code, f"{code} ({sym})") for code, sym in CURRENCY_SYMBOLS.items()],
        validators=[DataRequired()],
    )
    theme_preference = SelectField(
        "Default Theme",
        choices=[("light", "Light Mode"), ("dark", "Dark Mode")],
        validators=[DataRequired()],
    )
    submit = SubmitField("Save Profile")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField(
        "Current Password",
        validators=[DataRequired(message="Please enter your current password.")],
    )
    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="Please enter a new password."),
            Length(min=8, max=128, message="Password must be at least 8 characters long."),
        ],
    )
    confirm_new_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your new password."),
            EqualTo("new_password", message="New passwords must match."),
        ],
    )
    submit = SubmitField("Update Password")


class CategoryForm(FlaskForm):
    name = StringField(
        "Category Name",
        validators=[
            DataRequired(message="Category name is required."),
            Length(min=2, max=80),
        ],
    )
    type = SelectField(
        "Category Type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    color = StringField(
        "Badge Color",
        default="#1e3a8a",
        validators=[Optional(), Length(max=20)],
    )
    submit = SubmitField("Add Category")


class TransactionForm(FlaskForm):
    type = SelectField(
        "Transaction Type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    category_id = SelectField(
        "Category",
        coerce=int,
        validators=[DataRequired(message="Please select a category.")],
    )
    amount = DecimalField(
        "Amount",
        places=2,
        validators=[
            DataRequired(message="Amount is required."),
            NumberRange(
                min=Decimal("0.01"),
                max=Decimal("999999999.99"),
                message="Amount must be greater than zero.",
            ),
        ],
    )
    transaction_date = DateField(
        "Transaction Date",
        default=date.today,
        validators=[DataRequired(message="Date is required.")],
    )
    payment_method = SelectField(
        "Payment Method",
        choices=[(m, m) for m in PAYMENT_METHODS],
        validators=[Optional()],
    )
    description = TextAreaField(
        "Description",
        validators=[Optional(), Length(max=500)],
    )
    receipt = FileField(
        "Receipt Image (Optional)",
        validators=[
            Optional(),
            FileAllowed(
                ["jpg", "jpeg", "png", "gif", "webp"],
                "Only image files (JPG, PNG, GIF, WEBP) are allowed.",
            ),
        ],
    )
    make_recurring = BooleanField("Repeat this transaction automatically")
    frequency = SelectField(
        "Recurrence Frequency",
        choices=[
            ("monthly", "Monthly"),
            ("weekly", "Weekly"),
            ("daily", "Daily"),
            ("yearly", "Yearly"),
        ],
        default="monthly",
        validators=[Optional()],
    )
    submit = SubmitField("Save Transaction")


class RecurringTransactionForm(FlaskForm):
    type = SelectField(
        "Type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    category_id = SelectField(
        "Category",
        coerce=int,
        validators=[DataRequired()],
    )
    amount = DecimalField(
        "Amount",
        places=2,
        validators=[
            DataRequired(),
            NumberRange(min=Decimal("0.01"), max=Decimal("999999999.99")),
        ],
    )
    frequency = SelectField(
        "Frequency",
        choices=[
            ("daily", "Daily"),
            ("weekly", "Weekly"),
            ("monthly", "Monthly"),
            ("yearly", "Yearly"),
        ],
        default="monthly",
        validators=[DataRequired()],
    )
    start_date = DateField(
        "Start / Next Due Date",
        default=date.today,
        validators=[DataRequired()],
    )
    payment_method = SelectField(
        "Payment Method",
        choices=[(m, m) for m in PAYMENT_METHODS],
        validators=[Optional()],
    )
    description = StringField(
        "Description",
        validators=[Optional(), Length(max=500)],
    )
    submit = SubmitField("Save Recurring Rule")


class BudgetForm(FlaskForm):
    category_id = SelectField(
        "Budget Scope",
        coerce=int,
        validators=[DataRequired()],
    )
    amount = DecimalField(
        "Monthly Limit",
        places=2,
        validators=[
            DataRequired(message="Budget amount is required."),
            NumberRange(
                min=Decimal("0.01"),
                max=Decimal("999999999.99"),
                message="Budget must be greater than zero.",
            ),
        ],
    )
    month = IntegerField(
        "Month",
        default=lambda: date.today().month,
        validators=[DataRequired(), NumberRange(min=1, max=12)],
    )
    year = IntegerField(
        "Year",
        default=lambda: date.today().year,
        validators=[DataRequired(), NumberRange(min=2000, max=2100)],
    )
    submit = SubmitField("Save Budget")


class SavingsGoalForm(FlaskForm):
    title = StringField(
        "Goal Title",
        validators=[
            DataRequired(message="Goal title is required."),
            Length(min=2, max=120),
        ],
    )
    target_amount = DecimalField(
        "Target Amount",
        places=2,
        validators=[
            DataRequired(message="Target amount is required."),
            NumberRange(min=Decimal("0.01"), max=Decimal("999999999.99")),
        ],
    )
    saved_amount = DecimalField(
        "Saved Amount",
        places=2,
        default=Decimal("0.00"),
        validators=[
            Optional(),
            NumberRange(min=Decimal("0.00"), max=Decimal("999999999.99")),
        ],
    )
    target_date = DateField(
        "Target Date (Optional)",
        validators=[Optional()],
    )
    submit = SubmitField("Save Goal")

    def validate_saved_amount(self, field):
        if field.data is not None and field.data < Decimal("0.00"):
            raise ValidationError("Saved amount cannot be negative.")


class SavingsContributionForm(FlaskForm):
    amount = DecimalField(
        "Contribution Amount",
        places=2,
        validators=[
            DataRequired(message="Amount is required."),
            NumberRange(
                min=Decimal("0.01"),
                max=Decimal("999999999.99"),
                message="Contribution must be positive.",
            ),
        ],
    )
    submit = SubmitField("Add Funds")
