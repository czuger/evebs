import json
import logging
import logging.handlers
import os
from typing import NotRequired, TypedDict, cast
from urllib.parse import urlsplit, urlunsplit

from pythonjsonlogger import jsonlogger

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(BASE_DIR, 'data')


class _EsiSettings(TypedDict):
    client_id: str
    secret_key: str


class _DatabaseSettings(TypedDict, total=False):
    host: str
    user: str
    password: str
    port: int
    name: str
    admin_user: str
    admin_password: str


class _RuntimeConfig(TypedDict):
    esi: _EsiSettings
    redis_url: str
    database: NotRequired[_DatabaseSettings]
    secret_key: NotRequired[str]
    server_name: NotRequired[str]
    application_root: NotRequired[str]
    preferred_url_scheme: NotRequired[str]
    verbose_output: NotRequired[bool]


def _load_config() -> _RuntimeConfig:
    """Load the selected runtime configuration JSON.

    Raises:
        FileNotFoundError: The chosen configuration path does not exist.
    """
    config_file = os.getenv('EVEBS_CONFIG_FILE')
    env = os.getenv('FLASK_ENV', 'development')
    filename = 'production_config.json' if env == 'production' else 'dev_config.json'
    path = config_file or os.path.join(BASE_DIR, 'config', filename)
    if not os.path.exists(path):
        if config_file:
            raise FileNotFoundError(f"EVEBS_CONFIG_FILE points to a missing file: {path}")
        raise FileNotFoundError(
            f"config/{filename} not found. "
            f"Copy config/{filename}.example and fill in your credentials."
        )
    with open(path) as f:
        return cast(_RuntimeConfig, json.load(f))


_cfg = _load_config()


_test_mode = os.getenv('EVEBS_TEST_DB', '').lower() in ('1', 'true', 'yes')


def _build_database_uri() -> str:
    """Resolve the PostgreSQL app database, or its ``_test`` twin in test mode.

    Raises:
        ValueError: The config file has no database host.
    """
    db = _cfg.get('database', {})
    host = db.get('host')
    if not host:
        raise ValueError('config: database.host is required (evebs only runs on PostgreSQL).')
    user = db.get('user', '')
    port = db.get('port', 5432)
    name = db.get('name', '')
    if _test_mode:
        name = f'{name}_test'
    return f"postgresql+psycopg://{user}@{host}:{port}/{name}"


def _build_connect_args() -> dict[str, str]:
    """Driver arguments for the app database; the password stays out of the URL.

    Returns:
        ``{'password': ...}``, or an empty dict when no password is configured.
    """
    password = _cfg.get('database', {}).get('password', '')
    return {'password': password} if password else {}


TEST_REDIS_DB = 15


def _build_redis_url() -> str:
    """Resolve the Redis URL; tests always use their own database number."""
    url = _cfg['redis_url']
    if not _test_mode:
        return url
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f'/{TEST_REDIS_DB}'))


PER_PAGE = 20


class Config:
    SECRET_KEY = _cfg.get('secret_key', 'dev-secret-change-in-production')
    SQLALCHEMY_DATABASE_URI = _build_database_uri()
    DATABASE_CONNECT_ARGS = _build_connect_args()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # The daemon keeps connections for days; check them before use.
    SQLALCHEMY_ENGINE_OPTIONS = {'pool_pre_ping': True, 'connect_args': DATABASE_CONNECT_ARGS}

    SERVER_NAME          = _cfg.get('server_name')        or None
    APPLICATION_ROOT     = _cfg.get('application_root',   '/')
    PREFERRED_URL_SCHEME = _cfg.get('preferred_url_scheme', 'http')

    ESI_CLIENT_ID = _cfg['esi']['client_id']
    ESI_SECRET_KEY = _cfg['esi']['secret_key']

    EVE_SSO_AUTH_URL = 'https://login.eveonline.com/v2/oauth/authorize'
    EVE_SSO_TOKEN_URL = 'https://login.eveonline.com/v2/oauth/token'
    EVE_SSO_VERIFY_URL = 'https://esi.evetech.net/verify/'
    EVE_SSO_SCOPES = ' '.join([
        "esi-location.read_location.v1", "esi-industry.read_character_jobs.v1",
        "esi-assets.read_corporation_assets.v1", "publicData", "esi-universe.read_structures.v1",
        "esi-assets.read_assets.v1", "esi-markets.structure_markets.v1", "esi-markets.read_character_orders.v1",
        "esi-characters.read_blueprints.v1"
    ])

    PER_PAGE = PER_PAGE
    VERBOSE_OUTPUT = _cfg.get('verbose_output', False)
    REDIS_URL = _build_redis_url()


def _make_rotating_handler(log_dir: str, filename: str) -> logging.handlers.TimedRotatingFileHandler:
    """Create the daily JSON log handler used by web and background processes.

    Args:
        log_dir: Directory for the active log and rotated files.
        filename: Base filename before rotation adds the date suffix.
    """
    handler = logging.handlers.TimedRotatingFileHandler(
        filename=os.path.join(log_dir, filename),
        when='midnight',
        backupCount=30,
        encoding='utf-8',
    )
    handler.suffix = '%Y-%m-%d'
    handler.setFormatter(jsonlogger.JsonFormatter(
        '%(asctime)s %(name)s %(levelname)s %(message)s',
        datefmt='%Y-%m-%dT%H:%M:%SZ',
    ))
    return handler


def set_logger(name: str, level: int = logging.DEBUG) -> logging.Logger:
    """Create a named logger that writes exclusively to logs/<name>.log.

    Does not propagate to the root logger, so its messages never appear in
    evebs.log or on the console. Idempotent — safe to call at module level
    before setup_logging() runs; calling it a second time with the same name
    returns the existing logger unchanged.

    Args:
        name:  Logger name and stem of the output file (e.g. ``"timings"``
               → ``logs/timings.log``).
        level: Minimum log level for this logger. Defaults to ``logging.DEBUG``.

    Returns:
        The configured :class:`logging.Logger` instance.

    Example::

        _foo = set_logger('foo')
        _foo.info('hello')   # → logs/foo.log only
    """
    log_dir = os.path.join(BASE_DIR, 'logs')
    os.makedirs(log_dir, exist_ok=True)

    logger = logging.getLogger(name)
    logger.propagate = False
    logger.setLevel(level)

    if not logger.handlers:
        logger.addHandler(_make_rotating_handler(log_dir, f'{name}.log'))

    return logger


def setup_logging(level: int = logging.DEBUG, logger_name: str | None = None) -> None:
    """Configure the root logger with a JSON file handler and a plain-text console handler.

    Should be called once at process startup (app factory or script entry point).
    All loggers that propagate to root (the default) will write to the file and
    to stdout. Noisy third-party loggers (``urllib3``, ``esi.client``) are
    silenced to WARNING afterwards.

    Also bootstraps the dedicated ``timings`` logger via :func:`set_logger`, which
    writes to ``logs/timings.log`` independently of the root logger.

    Args:
        level:       Minimum log level applied to the root logger and the JSON
                     file handler. Defaults to ``logging.DEBUG``.
        logger_name: Stem of the output log file. When ``None`` (default) the
                     file is ``logs/evebs.log``; otherwise ``logs/<logger_name>.log``.
                     Useful for distinguishing process logs (e.g. ``"hourly"``
                     → ``logs/hourly.log``).
    """
    log_dir = os.path.join(BASE_DIR, 'logs')
    os.makedirs(log_dir, exist_ok=True)

    log_file = f'{logger_name}.log' if logger_name else 'evebs.log'

    root = logging.getLogger()
    root.setLevel(level)
    root.addHandler(_make_rotating_handler(log_dir, log_file))

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(
        '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
    ))
    root.addHandler(console_handler)

    logging.getLogger('urllib3.connectionpool').setLevel(logging.WARNING)
    logging.getLogger('evebs.core.esi.client').setLevel(logging.WARNING)

    set_logger('timings', level=logging.INFO)


def setup_process_logging(log_name: str, verbose: bool = False) -> logging.Logger:
    """Send the package's logs to ``logs/<log_name>.log`` (JSON) and stdout.

    Used by the daemon and by the manual scripts. It configures the ``evebs``
    logger only (never the root logger) and never opens ``logs/timings.log``.
    Idempotent: a second call keeps the handlers already attached.

    Args:
        log_name: Stem of the log file, e.g. ``"daemon"`` → ``logs/daemon.log``.
        verbose: Log at DEBUG level instead of INFO, ESI request logs included.

    Returns:
        The configured ``evebs`` logger.
    """
    log_dir = os.path.join(BASE_DIR, 'logs')
    os.makedirs(log_dir, exist_ok=True)

    logger = logging.getLogger('evebs')
    logger.setLevel(logging.DEBUG if verbose else logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        logger.addHandler(_make_rotating_handler(log_dir, f'{log_name}.log'))
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(logging.Formatter(
            '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S',
        ))
        logger.addHandler(console_handler)
    if not verbose:
        logging.getLogger('evebs.core.esi.client').setLevel(logging.WARNING)
    return logger
