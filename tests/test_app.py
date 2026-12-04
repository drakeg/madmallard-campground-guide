import unittest
import tempfile
import sqlite3
from contextlib import closing
from pathlib import Path
from app import create_app

class AppTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config=dict(TESTING=True,DATABASE=str(Path(tmp.name)/'test.db'),SECRET_KEY='s'*48,BOOTSTRAP='t'*48,SESSION_COOKIE_SECURE=False)
        self.client=create_app(self.config).test_client()
    def post(self,path,**data):
        with self.client.session_transaction() as sess:
            data.setdefault('csrf',sess.get('csrf',''))
        return self.client.post(path,data=data)
    def setup_owner(self):
        self.client.get('/setup')
        return self.post('/setup',name='Pine Hollow Demo',email='owner@example.test',password='demo-password-123',token='t'*48)
    def login(self):
        self.client.get('/login')
        return self.post('/login',email='owner@example.test',password='demo-password-123')
    def test_setup_persistence(self):
        self.assertEqual(self.setup_owner().status_code,302)
        self.assertEqual(self.client.get('/setup').status_code,404)
        self.assertEqual(self.login().status_code,302)
        self.assertIn(b'Pine Hollow Demo',self.client.get('/').data)
        self.client=create_app(self.config).test_client()
        self.assertEqual(self.login().status_code,302)
    def test_invalid_token_and_csrf(self):
        self.client.get('/setup')
        self.assertEqual(self.post('/setup',token='wrong').status_code,403)
        self.assertEqual(self.post('/setup',csrf='wrong').status_code,400)
    def test_revocation(self):
        self.setup_owner()
        self.login()
        with closing(sqlite3.connect(self.config['DATABASE'])) as db, db:
            db.execute('UPDATE account SET version=version+1')
        self.assertEqual(self.client.get('/').status_code,302)
    def test_health_and_anonymous(self):
        self.assertEqual(self.client.get('/health').json,{'status':'ok'})
        self.assertEqual(self.client.get('/').status_code,302)
