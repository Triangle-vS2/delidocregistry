import os, logging, configparser
from contextlib import contextmanager

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash

logger = logging.getLogger(__name__)


class DatabaseManager:
    def __init__(self, config_file='contacts.cfg'):
        self.connection = None
        self.config_file = config_file
        self._connect()

    def _connect(self):
        url = os.environ.get("DATABASE_URL")
        if url:
            self.connection = psycopg2.connect(url, cursor_factory=RealDictCursor)
        else:
            config = configparser.ConfigParser()
            config.read(self.config_file)
            cfg = config["database"]
            self.connection = psycopg2.connect(
                host=cfg['host'], user=cfg['user'], password=cfg['pass'],
                dbname=cfg['db'], port=cfg.get('port', '5432'),
                cursor_factory=RealDictCursor)
        self.connection.autocommit = False

    @contextmanager
    def get_cursor(self):
        if not self.connection or self.connection.closed:
            self._connect()
        cursor = self.connection.cursor()
        try:
            yield cursor
            self.connection.commit()
        except Exception as e:
            logger.error(f"Database error: {e}")
            self.connection.rollback()
            raise
        finally:
            cursor.close()

    # ... paste the rest of the methods unchanged, from execute_query()
    # through close() ...
