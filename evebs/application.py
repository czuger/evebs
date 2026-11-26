"""Build the web application and database-only script context."""

import json
from collections.abc import Iterable
from importlib import import_module
from wsgiref.types import StartResponse, WSGIApplication, WSGIEnvironment

from flask import Flask, redirect, render_template, request, url_for
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.wrappers import Response

from config import Config
from evebs.extensions import db, login_manager

_HTTP_MESSAGES = {
    400: 'La requête est invalide.',
    403: 'Vous n’avez pas accès à cette page.',
    404: 'La page demandée est introuvable.',
    405: 'Cette méthode HTTP n’est pas autorisée.',
    413: 'Les données envoyées sont trop volumineuses.',
    415: 'Ce format de données n’est pas pris en charge.',
    429: 'Trop de requêtes. Réessayez dans un instant.',
    500: 'Une erreur interne est survenue.',
    503: 'Le service est temporairement indisponible.',
}


def create_app(config_class: type[Config] = Config) -> Flask:
    """Build the web app with authentication, templates, routes, and proxy handling.

    Args:
        config_class: Settings for this application instance.

    Returns:
        The initialized Flask application.
    """
    app = create_db_app(config_class)
    login_manager.init_app(app)

    # Route imports open web log files, so defer them until the full app starts.
    import_module('evebs.helpers').register(app)
    import_module('evebs.blueprints').register_blueprints(app)
    app.register_error_handler(401, _unauthorized)
    app.register_error_handler(HTTPException, _http_error)

    root = app.config.get('APPLICATION_ROOT', '/')
    if root and root != '/':
        app.wsgi_app = _with_application_root(app.wsgi_app, root)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
    return app


def create_db_app(config_class: type[Config] = Config) -> Flask:
    """Build a minimal app so a job can use the configured database session.

    Args:
        config_class: Settings for the script's application context.

    Returns:
        A Flask app with its SQLAlchemy extension initialized.
    """
    app = Flask('evebs')
    app.config.from_object(config_class)
    db.init_app(app)
    return app


def _unauthorized(_error: HTTPException) -> Response:
    """Redirect unauthorized requests to the EVE sign-in route.

    Args:
        _error: Unauthorized request raised by the web application.
    """
    return redirect(url_for('auth.login'))


def _http_error(error: HTTPException) -> Response:
    """Localize an HTTP error while keeping its status and protocol headers.

    Args:
        error: Werkzeug exception raised during request dispatch.

    Returns:
        The original response with a French HTML or JSON body.
    """
    response = error.get_response()
    status = response.status_code
    message = _HTTP_MESSAGES.get(status, 'La requête n’a pas pu aboutir.')
    if request.is_json or request.accept_mimetypes.best == 'application/json':
        response.set_data(json.dumps({'error': message}, ensure_ascii=False))
        response.mimetype = 'application/json'
    else:
        response.set_data(render_template('http_error.html', status=status, message=message))
        response.mimetype = 'text/html'
    return response


def _with_application_root(application: WSGIApplication, root: str) -> WSGIApplication:
    """Adapt requests for a deployment mounted under a URL prefix.

    Args:
        application: WSGI application wrapped by the prefix handler.
        root: Public URL prefix, including its leading slash.

    Returns:
        A WSGI application that strips the prefix before route dispatch.
    """
    def inject_script_name(
        environ: WSGIEnvironment, start_response: StartResponse,
    ) -> Iterable[bytes]:
        """Expose the mount point for routing and URL generation.

        Args:
            environ: WSGI request environment to adjust.
            start_response: Server callback for the response headers.
        """
        path = environ.get('PATH_INFO', '/')
        if path == root or path.startswith(root + '/'):
            environ['PATH_INFO'] = path[len(root):] or '/'
        environ['SCRIPT_NAME'] = root
        return application(environ, start_response)

    return inject_script_name
