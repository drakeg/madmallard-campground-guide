import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from app import create_app
from database import Database

@unittest.skipUnless(os.getenv('TEST_POSTGRES_URL'), 'Dedicated PostgreSQL CI database required')
class PostgreSQLTests(unittest.TestCase):
    def setUp(self):
        # Only use an explicitly supplied disposable database. Never use GUIDE_DATABASE_URL.
        self.url = os.environ['TEST_POSTGRES_URL']
        self.store = Database(None, self.url)
        self.config = dict(TESTING=True, DATABASE_URL=self.url, SECRET_KEY='s'*48,
                           BOOTSTRAP='t'*48, SESSION_COOKIE_SECURE=False)
        self.app = create_app(self.config)
        with closing(self.store.connect()) as conn, self.store.write(conn):
            for table in ('guide_publication', 'guide_draft', 'invitation', 'activity', 'login_budget', 'account', 'branding', 'campground'):
                conn.execute('DELETE FROM ' + table)
    def post(self, client, path, **data):
        with client.session_transaction() as sess:
            data.setdefault('csrf', sess['csrf'])
        return client.post(path, data=data)
    def setup_owner(self, client):
        client.get('/setup')
        return self.post(client, '/setup', token='t'*48, name='Lake View',
                         email='owner@example.test', password='test-password-123')
    def login(self, client, password='test-password-123'):
        client.get('/login')
        return self.post(client, '/login', email='owner@example.test', password=password)
    def test_restart_recovery_and_revocation(self):
        client = self.app.test_client()
        self.assertEqual(self.setup_owner(client).status_code, 302)
        self.assertEqual(client.get('/setup').status_code, 404)
        second = create_app(self.config)
        client = second.test_client()
        self.assertEqual(self.login(client).status_code, 302)
        self.assertIn(b'Lake View', client.get('/').data)
        result = second.test_cli_runner().invoke(args=['recover-owner'],
            input='replacement-password\nreplacement-password\n')
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(client.get('/').status_code, 302)
        self.assertEqual(self.login(client, 'replacement-password').status_code, 302)
    def test_concurrent_bootstrap(self):
        def attempt(_):
            return self.setup_owner(self.app.test_client()).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt, range(2))), [302, 404])
        with closing(self.store.connect()) as conn:
            self.assertEqual(conn.execute('SELECT count(*) AS n FROM account').fetchone()['n'], 1)
            self.assertEqual(conn.execute('SELECT count(*) AS n FROM activity').fetchone()['n'], 1)
    def test_shared_throttle(self):
        from unittest.mock import patch
        client = self.app.test_client()
        self.assertEqual(self.setup_owner(client).status_code, 302)
        with patch('app.time.time', return_value=1800000000):
            for _ in range(10):
                self.assertEqual(self.login(client, 'incorrect').status_code, 401)
            second = create_app(self.config).test_client()
            self.assertEqual(self.login(second).status_code, 429)
