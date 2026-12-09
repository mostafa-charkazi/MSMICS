from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
from models import User
from extensions import db
from werkzeug.security import check_password_hash, generate_password_hash

login_bp = Blueprint("login", __name__)

@login_bp.route("/login", methods=["GET", "POST"], strict_slashes=False)
def login_overview():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.dashboard_overview"))

    if request.method == "POST":
        identity = request.form.get("identity")
        passcode = request.form.get("passcode")
        persist = request.form.get("persist") == "on"

        user = User.query.filter((User.username == identity) | (User.email == identity)).first()

        if user and check_password_hash(user.password, passcode):
            login_user(user, remember=persist)
            return redirect(url_for("dashboard.dashboard_overview"))
        else:
            flash("Invalid credentials. Access denied.", "error")

    return render_template("login/login.html")


@login_bp.route("/logout", strict_slashes=False)
@login_required
def logout():
    logout_user()
    return redirect(url_for("login.login_overview"))


@login_bp.route("/profile", methods=["GET", "POST"], strict_slashes=False)
@login_required
def profile():
    if request.method == "POST":
        email = request.form.get("email")
        phone = request.form.get("phone")
        new_password = request.form.get("new_password")
        confirm_password = request.form.get("confirm_password")

        # Update basic info
        current_user.email = email
        current_user.phone = phone

        # Handle password change if filled out
        if new_password:
            if new_password != confirm_password:
                flash("New passwords do not match.", "error")
                return redirect(url_for("login.profile"))
            
            current_user.password = generate_password_hash(new_password)
            flash("Password updated successfully.", "success")

        db.session.commit()
        flash("Profile updated successfully.", "success")
        return redirect(url_for("login.profile"))

    return render_template("login/profile.html")