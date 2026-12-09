from flask import Blueprint, render_template
from flask_login import login_required

system_error_bp = Blueprint("system_error", __name__)

@system_error_bp.app_errorhandler(404)
def not_found_error(error):
    return render_template("system_error/code.html", error_code=404, error_message="Page Not Found"), 404

@system_error_bp.app_errorhandler(403)
def forbidden_error(error):
    return render_template("system_error/code.html", error_code=403, error_message="Forbidden Access"), 403

@system_error_bp.app_errorhandler(500)
def internal_error(error):
    return render_template("system_error/code.html", error_code=500, error_message="Internal Server Error"), 500

# Optional: Catch-all for any other generic HTTP exceptions
from werkzeug.exceptions import HTTPException
@system_error_bp.app_errorhandler(HTTPException)
def handle_exception(e):
    return render_template("system_error/code.html", error_code=e.code, error_message=e.name), e.code