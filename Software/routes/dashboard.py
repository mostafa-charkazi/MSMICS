from flask import Blueprint, render_template
from flask_login import login_required
from models import Sensor

dashboard_bp = Blueprint("dashboard", __name__)

@dashboard_bp.route("/")
@login_required
def dashboard_overview():
    """Handles requests to /"""
    sensors=Sensor.query.filter_by(is_active=True).all()
    return render_template("dashboard/code.html", sensors=sensors)