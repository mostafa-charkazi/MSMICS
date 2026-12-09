from flask import Blueprint, render_template, jsonify
from flask_login import login_required
from models import db, Sensor

# Define the blueprint
sensors_bp = Blueprint("sensors", __name__)


@sensors_bp.route("/")
@login_required
def sensors_overview():
    """Handles requests to /sensors/"""
    sensors = Sensor.query.all()
    return render_template('sensors/code.html', sensors=sensors)