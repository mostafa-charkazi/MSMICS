from flask import Blueprint, render_template
from flask_login import login_required
from models import ActivityLog

activity_log_bp = Blueprint("activity_log", __name__)

@activity_log_bp.route("/")
@login_required
def activity_log_overview():
    """Handles requests to /activity-log/"""
    logs = ActivityLog.query.order_by(ActivityLog.timestamp.desc()).all()
    return render_template("activity_log/code.html", logs=logs)