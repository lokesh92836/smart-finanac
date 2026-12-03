from flask import Blueprint, Response, render_template, request
from flask_login import current_user, login_required

from app.services.finance import (
    export_transactions_csv,
    get_report_analytics,
    process_due_recurring_transactions,
)

reports_bp = Blueprint("reports", __name__)


@reports_bp.route("/reports")
@login_required
def index():
    process_due_recurring_transactions(current_user.id)
    period = request.args.get("period", "monthly")
    start_str = request.args.get("start_date", "")
    end_str = request.args.get("end_date", "")

    analytics = get_report_analytics(
        current_user.id, period=period, start_str=start_str, end_str=end_str
    )

    return render_template(
        "reports.html",
        analytics=analytics,
        period=analytics["period"],
        start_date=analytics["start_date"].isoformat(),
        end_date=analytics["end_date"].isoformat(),
    )


@reports_bp.route("/reports/export/csv")
@login_required
def export_csv():
    period = request.args.get("period", "monthly")
    start_str = request.args.get("start_date", "")
    end_str = request.args.get("end_date", "")

    analytics = get_report_analytics(
        current_user.id, period=period, start_str=start_str, end_str=end_str
    )
    csv_content = export_transactions_csv(analytics["transactions"])

    filename = f"smart_expense_report_{analytics['period']}_{analytics['start_date'].isoformat()}_{analytics['end_date'].isoformat()}.csv"
    return Response(
        csv_content,
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )
