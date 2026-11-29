"""Database extension shared by the web app, the daemon and scripts."""

from flask import Flask
from flask_sqlalchemy import SQLAlchemy

from evebs.core.config import Config

db = SQLAlchemy()


def create_db_app(config_class: type[Config] = Config) -> Flask:
    """Build a minimal app so a process can use the configured database session.

    Args:
        config_class: Settings for the process's application context.

    Returns:
        A Flask app with only its SQLAlchemy extension initialized.
    """
    app = Flask('evebs.core')
    app.config.from_object(config_class)
    db.init_app(app)
    return app
