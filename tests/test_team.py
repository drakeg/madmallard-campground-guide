import os
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from app import create_app
from database import Database

PASSWORD = 'example-password-123'

class TeamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = dict(TESTING=True, DATABASE=str(Path(tmp.name)/'guide.db'),
                           DATABASE_URL=None, SECRET_KEY='s'*48, BOOTSTRAP='t'*48,
                           SESSION_COOKIE_SECURE=False)
        self.initialize()

    def initialize(self):
        self.app = create_app(self.config)
        self.store = Database(self.config.get('DATABASE'), self.config['DATABASE_URL'])
        if self.config['DATABASE_URL']:
            with closing(self.store.connect()) as conn, self.store.write(conn):
                for table in ('invitation','activity','login_budget','account','campground'):
                    conn.execute('DELETE FROM '+table)
        self.owner = self.app.test_client()
        self.assertEqual(self.post(self.owner,'/setup',name='Lake View',email='owner@example.test',
                                   password=PASSWORD,token='t'*48).status_code,302)
        self.login(self.owner,'owner@example.test')

    def post(self, client, path, **data):
        client.get('/health')
        with client.session_transaction() as sess:
            data.setdefault('csrf',sess['csrf'])
        return client.post(path,data=data)

    def login(self, client, email):
        self.assertEqual(self.post(client,'/login',email=email,password=PASSWORD).status_code,302)

    def invite(self, actor, email, role):
        result=self.post(actor,'/team/invite',email=email,role=role)
        self.assertEqual(result.status_code,200)
        return re.search(r'readonly value="([^"]+)"',result.get_data(as_text=True)).group(1)

    def member(self, email, role, actor=None):
        code=self.invite(actor or self.owner,email,role)
        client=self.app.test_client()
        self.assertEqual(self.post(client,'/join',code=code,password=PASSWORD).status_code,302)
        self.login(client,email)
        return client

    def ident(self,table,email):
        with closing(self.store.connect()) as conn:
            return self.store.execute(conn,'SELECT id FROM '+table+' WHERE email=?',(email,)).fetchone()['id']

    def test_two_admins_and_permissions(self):
        a=self.member('a@example.test','admin')
        b=self.member('b@example.test','admin')
        desk=self.member('desk@example.test','frontdesk',a)
        self.assertEqual(a.get('/team').status_code,200)
        self.assertEqual(b.get('/team').status_code,200)
        self.assertEqual(desk.get('/team').status_code,403)
        self.assertEqual(self.post(desk,'/team/invite',email='x@example.test',role='editor').status_code,403)
        self.assertEqual(self.post(a,'/team/invite',email='x@example.test',role='admin').status_code,403)
        self.assertEqual(self.post(a,'/team/member/'+str(self.ident('account','b@example.test')),role='editor',active='0').status_code,403)
        self.assertEqual(self.post(self.owner,'/team/member/'+str(self.ident('account','owner@example.test')),role='editor',active='0').status_code,403)
        self.assertEqual(self.post(a,'/team/member/'+str(self.ident('account','desk@example.test')),role='frontdesk',active='0').status_code,302)
        self.assertEqual(desk.get('/').status_code,302)
        self.assertEqual(self.post(desk,'/login',email='desk@example.test',password=PASSWORD).status_code,401)
        self.assertIn(b'member.access_changed',self.owner.get('/team/activity').data)
        self.assertEqual(a.get('/team/activity').status_code,403)

    def test_invite_expiry_revocation_replay_and_hash(self):
        code=self.invite(self.owner,'one@example.test','editor')
        with closing(self.store.connect()) as conn:
            row=self.store.execute(conn,'SELECT digest FROM invitation WHERE email=?',('one@example.test',)).fetchone()
            self.assertNotEqual(row['digest'],code)
        newcomer=self.app.test_client()
        with patch('app.time.time',return_value=10**10):
            self.assertEqual(self.post(newcomer,'/join',code=code,password=PASSWORD).status_code,404)
        self.assertEqual(self.post(self.owner,'/team/invite/'+str(self.ident('invitation','one@example.test'))+'/revoke').status_code,302)
        self.assertEqual(self.post(newcomer,'/join',code=code,password=PASSWORD).status_code,404)
        fresh=self.invite(self.owner,'one@example.test','editor')
        def accept(_):
            return self.post(self.app.test_client(),'/join',code=fresh,password=PASSWORD).status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(accept,range(2))),[302,404])
        self.assertEqual(self.post(newcomer,'/join',code=fresh,password=PASSWORD).status_code,404)

    def test_transfer_and_csrf(self):
        admin=self.member('admin@example.test','admin')
        ident=self.ident('account','admin@example.test')
        path='/team/transfer/'+str(ident)
        self.assertEqual(self.post(admin,path,password=PASSWORD).status_code,403)
        self.assertEqual(self.post(self.owner,path,password=PASSWORD,csrf='wrong').status_code,400)
        self.assertEqual(self.post(self.owner,path,password='wrong').status_code,403)
        self.assertEqual(self.post(self.owner,path,password=PASSWORD).status_code,302)
        self.assertEqual(admin.get('/').status_code,302)
        self.assertEqual(self.owner.get('/').status_code,302)
        self.login(admin,'admin@example.test')
        self.login(self.owner,'owner@example.test')
        self.assertEqual(admin.get('/team/activity').status_code,200)
        self.assertEqual(self.owner.get('/team/activity').status_code,403)
        with closing(self.store.connect()) as conn:
            rows=self.store.execute(conn,"SELECT email FROM account WHERE role='owner'").fetchall()
            self.assertEqual([r['email'] for r in rows],['admin@example.test'])

@unittest.skipUnless(os.getenv('TEST_POSTGRES_URL'),'Dedicated PostgreSQL CI database required')
class PostgreSQLTeamTests(TeamTests):
    def setUp(self):
        self.config=dict(TESTING=True,DATABASE_URL=os.environ['TEST_POSTGRES_URL'],
                         SECRET_KEY='s'*48,BOOTSTRAP='t'*48,SESSION_COOKIE_SECURE=False)
        self.initialize()
