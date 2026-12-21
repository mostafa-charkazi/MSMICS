from flask import Blueprint, render_template
from flask_login import login_required
from models import Sensor, Actuator, AutomationRule

automation_rules_bp = Blueprint("automation_rules", __name__)


@automation_rules_bp.route("/")
@login_required
def automation_rules_overview():
    """Handles requests to /automation-rules/"""
    sensors = Sensor.query.filter_by(is_active=True).order_by(Sensor.id).all()
    actuators = Actuator.query.order_by(Actuator.id).all()
    rules = AutomationRule.query.order_by(AutomationRule.id).all()

    return render_template(
        "automation_rules/code.html",
        sensors=sensors,
        actuators=actuators,
        rules=rules,
    )