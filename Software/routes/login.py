from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, login_required, current_user
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import User

login_bp = Blueprint("login", __name__)


@login_bp.route("/login", methods=["GET", "POST"], strict_slashes=False)
def login_overview():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.dashboard_overview"))

    if request.method == "POST":
        identity = (request.form.get("identity") or "").strip()
        passcode = request.form.get("passcode") or ""
        persist = request.form.get("persist") == "on"

        user = User.query.filter(
            (User.username == identity) | (User.email == identity)
        ).first()

        if user and passcode and check_password_hash(user.password, passcode):
            login_user(user, remember=persist)
            return redirect(url_for("dashboard.dashboard_overview"))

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
        email = (request.form.get("email") or "").strip()
        phone = (request.form.get("phone") or "").strip() or None
        current_password = request.form.get("current_password") or ""
        new_password = request.form.get("new_password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        if not email or "@" not in email:
            flash("Please provide a valid email address.", "error")
            return redirect(url_for("login.profile"))

        # Check for duplicate email owned by another account
        existing_email = User.query.filter(
            User.email == email, User.id != current_user.id
        ).first()
        if existing_email:
            flash("That email address is already in use by another operator.", "error")
            return redirect(url_for("login.profile"))

        password_changed = False
        if new_password or confirm_password:
            if not current_password or not check_password_hash(current_user.password, current_password):
                flash("Current password is incorrect.", "error")
                return redirect(url_for("login.profile"))
            if len(new_password) < 8:
                flash("New password must be at least 8 characters long.", "error")
                return redirect(url_for("login.profile"))
            if new_password != confirm_password:
                flash("New passwords do not match.", "error")
                return redirect(url_for("login.profile"))

            current_user.password = generate_password_hash(new_password)
            password_changed = True

        current_user.email = email
        current_user.phone = phone

        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("Unable to save profile due to a conflicting email address.", "error")
            return redirect(url_for("login.profile"))

        if password_changed:
            flash("Profile and password updated successfully.", "success")
        else:
            flash("Profile updated successfully.", "success")
        return redirect(url_for("login.profile"))

    return render_template("login/profile.html")