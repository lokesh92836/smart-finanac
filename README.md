# Smart Expense Tracker

A full-stack personal finance management web application built with **Python 3**, **Flask**, **Flask-SQLAlchemy**, **Flask-Login**, **Flask-WTF**, **Bootstrap 5**, and **Chart.js**.

## Key Features

- **User Authentication & Security**: Registration, login, logout, Werkzeug password hashing, email validation, CSRF protection, strong session protection, per-user data isolation, and secure receipt image uploads.
- **Interactive Financial Dashboard**: Real-time summary cards (Total Income, Total Expenses, Available Balance, Monthly Savings), date-range filtering, 4 Chart.js visualizations (Income vs Expense bar chart, Expense Category donut chart, Monthly Spending Trend, Weekly Expense Analysis), budget progress, savings goals, alerts, and smart financial insights.
- **Income & Expense Management**: Dedicated Income and Expense modules plus a unified Transaction History ledger with pagination, multi-criteria search, date/amount/category filtering, sorting, and receipt image attachments.
- **Monthly Budgeting**: Overall monthly budget and category-wise limits with dynamic progress bars, **80% warning** alerts, **>100% exceeded** alerts, and remaining balance tracking.
- **Savings Goals**: Create financial targets with target dates, contribute funds incrementally, edit/delete goals, and monitor completion percentages.
- **Reports & Analytics**: Daily, weekly, monthly, yearly, and custom date-range reports with Chart.js comparisons, category breakdown tables, **CSV export**, and **print-ready** statement layout.
- **Advanced Capabilities**: Recurring income/expense automation, custom categories, light/dark mode toggle persisted to user profile, configurable currency symbol, and account profile management.

## Project Structure

```text
expense_tracker/
├── app/
│   ├── __init__.py
│   ├── extensions.py
│   ├── forms.py
│   ├── models.py
│   ├── routes/
│   │   ├── auth.py
│   │   ├── budgets.py
│   │   ├── dashboard.py
│   │   ├── reports.py
│   │   ├── savings.py
│   │   └── transactions.py
│   ├── services/
│   │   └── finance.py
│   ├── static/
│   │   ├── css/style.css
│   │   ├── js/script.js
│   │   └── images/logo.svg
│   └── templates/
├── tests/
│   └── test_app.py
├── config.py
├── run.py
├── requirements.txt
├── .env.example
└── .gitignore
```

## Installation & Execution (Windows)

### Windows PowerShell

```powershell
cd expense_tracker
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python run.py
```

### Windows Command Prompt (CMD)

```cmd
cd expense_tracker
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
copy .env.example .env
python run.py
```

Open your browser and visit: `http://127.0.0.1:5000`

## Running Tests

```powershell
cd expense_tracker
.\.venv\Scripts\python.exe -m pytest -v
```

## PostgreSQL Support

The SQLAlchemy models and configuration are PostgreSQL-compatible (`Numeric(12, 2)` for Decimal precision, explicit foreign keys, and `pool_pre_ping`). To switch from SQLite to PostgreSQL:
1. Install `psycopg2-binary`.
2. Update `DATABASE_URL` in `.env` (for example: `postgresql+psycopg2://user:password@localhost:5432/expense_tracker`).
