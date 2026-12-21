"""
MSMICS - Multi-Sensor Monitoring and Intelligent Control System
"""
from flask import Flask
from config import Config
from extensions import db, login_manager, mqtt, migrate
from models import User

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)

    mqtt.app = app 
    import mqtt_handler
    mqtt.init_app(app)
    mqtt_handler.start_api_sensor_poller(app, interval_seconds=5)

    login_manager.init_app(app)
    login_manager.login_view = "login.login_overview" # Redirects here if unauthorized
    login_manager.login_message = "Please log in to access the workstation."

    # User Loader for Flask-Login
    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))
    
    # ---------------------------------------------------------------
    # Register all blueprints. Each blueprint lives in routes/ and is
    # responsible for exactly one section of the dashboard.
    # ---------------------------------------------------------------
    from routes.system_error     import system_error_bp
    from routes.api              import api_bp
    from routes.login            import login_bp
    from routes.dashboard        import dashboard_bp
    from routes.sensors          import sensors_bp
    from routes.actuators        import actuators_bp
    from routes.automation_rules import automation_rules_bp
    from routes.activity_log     import activity_log_bp
    from routes.analytics        import analytics_bp
    
    # Register blueprints with corresponding URL prefixes
    app.register_blueprint(login_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(sensors_bp,          url_prefix="/sensors")
    app.register_blueprint(actuators_bp,        url_prefix="/actuators")
    app.register_blueprint(activity_log_bp,     url_prefix="/activity-log")
    app.register_blueprint(automation_rules_bp, url_prefix="/automation-rules")
    app.register_blueprint(analytics_bp,        url_prefix="/analytics")
    app.register_blueprint(api_bp,              url_prefix="/api")
    app.register_blueprint(system_error_bp)
    

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host=app.config.get("HOST"),
        port=app.config.get("PORT"),
        debug=app.config.get("DEBUG"),
        use_reloader=False,
        threaded=True,
    )