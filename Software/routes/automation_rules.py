from flask import Blueprint, render_template
from flask_login import login_required
from models import db, Sensor, Actuator, AutomationRule

automation_rules_bp = Blueprint("automation_rules", __name__)

@automation_rules_bp.route("/")
@login_required
def automation_rules_overview():
    """Handles requests to /automation-rules/"""

    sensors = Sensor.query.filter_by(is_active=True).all()
    actuators = Actuator.query.all()
    rules = AutomationRule.query.all()

    return render_template('automation_rules/code.html', sensors=sensors, actuators=actuators, rules=rules)