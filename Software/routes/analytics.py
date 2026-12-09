from flask import Blueprint, render_template
from flask_login import login_required
from models import Sensor

analytics_bp = Blueprint("analytics", __name__)

@analytics_bp.route("/")
@login_required
def analytics_overview():
    sensors = Sensor.query.filter_by(is_active=True).all()
    return render_template("analytics/code.html", sensors=sensors)