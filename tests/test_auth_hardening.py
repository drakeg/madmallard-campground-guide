import concurrent.futures
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from app import create_app

class AuthHardeningTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=str(Path(tmp.name)/'guide.db')
        self.app=create_app(dict(TESTING=True,DATABASE=self.path,SECRET_KEY='s'*48,BOOTSTRAP='t'*48,SESSION_COOKIE_SECURE=False))
        self.client=self.app.test_client()

    def post(self,client,url,**data):
        client.get(url)
        with client.session_transaction() as sess:
            data['csrf']=sess['csrf']
        return client.post(url,data=data)

    def setup_owner(self):
        return self.post(self.client,'/setup',token='t'*48,name='Demo',email='owner@example.test',password='fictional-password-123')

    def test_concurrent_setup(self):
        barrier=threading.Barrier(2)
        def attempt(index):
            with self.app.test_client() as client:
                client.get('/setup')
                with client.session_transaction() as sess:
                    csrf=sess['csrf']
                barrier.wait(timeout=10)
                return client.post('/setup',data=dict(csrf=csrf,token='t'*48,name='Demo',email=f'owner{index}@example.test',password='fictional-password-123')).status_code
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(attempt,range(2)))
        self.assertEqual(sorted(results),[302,404])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM account WHERE role='owner'").fetchone()[0],1)

    def test_throttle_shared_and_resets(self):
        self.setup_owner()
        with patch('app.time.time',return_value=1800000000):
            for _ in range(10):
                self.assertEqual(self.post(self.app.test_client(),'/login',email='unknown@example.test',password='incorrect').status_code,401)
            response=self.post(self.client,'/login',email='owner@example.test',password='fictional-password-123')
            self.assertEqual(response.status_code,429)
        with patch('app.time.time',return_value=1800000060):
            self.assertEqual(self.post(self.client,'/login',email='owner@example.test',password='fictional-password-123').status_code,302)

    def test_recovery_revokes_session(self):
        self.setup_owner()
        self.assertEqual(self.post(self.client,'/login',email='owner@example.test',password='fictional-password-123').status_code,302)
        result=self.app.test_cli_runner().invoke(args=['recover-owner'],input='new-fictional-password\nnew-fictional-password\n')
        self.assertEqual(result.exit_code,0,result.output)
        self.assertEqual(self.client.get('/').status_code,302)
        self.assertEqual(self.post(self.client,'/login',email='owner@example.test',password='fictional-password-123').status_code,401)
        self.assertEqual(self.post(self.client,'/login',email='owner@example.test',password='new-fictional-password').status_code,302)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM activity WHERE event='owner.recovery'").fetchone()[0],1)
