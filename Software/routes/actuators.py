from flask import render_template, Blueprint
from flask_login import login_required
from models import db, Actuator


# Define the blueprint
actuators_bp = Blueprint("actuators", __name__)

@actuators_bp.route('/')
@login_required
def actuators_overview():
    actuators = Actuator.query.all()
    return render_template('actuators/code.html', actuators=actuators)
