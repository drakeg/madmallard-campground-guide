import os
import io
import struct
import zlib
from branding import PNG, png_chunk, normalize_logo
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
                for table in ('guide_publication','guide_draft','invitation','activity','login_budget','account','branding','campground'):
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

    def test_draft_permissions_and_publishing(self):
        desk=self.member('desk@example.test','frontdesk')
        editor=self.member('editor@example.test','editor')
        admin=self.member('admin@example.test','admin')
        guest=self.app.test_client()
        self.assertEqual(guest.get('/content').status_code,403)
        self.assertEqual(guest.get('/content/preview').status_code,403)
        self.assertEqual(self.post(desk,'/content/office',body='8 AM',version='0').status_code,302)
        self.assertEqual(self.post(desk,'/content/rules',body='No pets',version='0').status_code,403)
        self.assertEqual(self.post(editor,'/content/rules',body='<script>alert(1)</script>',version='0').status_code,302)
        self.assertEqual(self.post(editor,'/content/private',body='Secret',version='0').status_code,404)
        self.assertNotIn(b'8 AM',guest.get('/guide').data)
        preview=admin.get('/content/preview').get_data(as_text=True)
        self.assertIn('8 AM',preview)
        self.assertIn('&lt;script&gt;',preview)
        self.assertNotIn('<script>alert(1)</script>',preview)
        digest=re.search(r'name="snapshot" value="([^"]+)"',preview).group(1)
        self.assertEqual(self.post(editor,'/content/publish',snapshot=digest).status_code,403)
        self.assertEqual(self.post(desk,'/content/office',body='9 AM',version='1').status_code,302)
        self.assertEqual(self.post(editor,'/content/office',body='10 AM',version='1').status_code,409)
        self.assertEqual(self.post(admin,'/content/publish',snapshot=digest).status_code,409)
        preview=admin.get('/content/preview').get_data(as_text=True)
        digest=re.search(r'name="snapshot" value="([^"]+)"',preview).group(1)
        self.assertEqual(self.post(admin,'/content/publish',snapshot=digest).status_code,302)
        self.assertIn(b'9 AM',guest.get('/guide').data)
        self.assertEqual(self.post(editor,'/content/office',body='10 AM',version='2').status_code,302)
        self.assertIn(b'9 AM',guest.get('/guide').data)
        restarted=create_app(self.config).test_client()
        self.assertIn(b'9 AM',restarted.get('/guide').data)
        self.assertNotIn(b'10 AM',restarted.get('/guide').data)
        self.assertIn(b'guide.published',self.owner.get('/team/activity').data)

    def test_branding_settings(self):
        admin=self.member('admin@example.test','admin')
        desk=self.member('desk@example.test','frontdesk')
        guest=self.app.test_client()
        self.assertEqual(guest.get('/settings').status_code,403)
        self.assertEqual(desk.get('/settings').status_code,403)
        self.assertEqual(guest.get('/branding/logo.png').status_code,404)
        fields=dict(name='Lakeside & Pines',accent='#234b36',phone='555-0100',
                    contact_email='office@example.test',origin='https://guide.example.test/',version='0')
        self.assertEqual(self.post(desk,'/settings',**fields).status_code,403)
        self.assertEqual(self.post(admin,'/settings',**dict(fields,accent='#ffffff')).status_code,400)
        self.assertEqual(self.post(admin,'/settings',**dict(fields,origin='javascript:alert(1)')).status_code,400)
        self.assertEqual(self.post(admin,'/settings',**dict(fields,csrf='wrong')).status_code,400)
        self.assertEqual(self.post(admin,'/settings',**dict(fields,logo=(io.BytesIO(b'<svg/>'),'logo.png'))).status_code,400)
        header=struct.pack('>IIBBBBB',1,1,8,6,0,0,0)
        logo=PNG+png_chunk(b'IHDR',header)+png_chunk(b'tEXt',b'secret'+bytes([0])+b'metadata')+png_chunk(b'IDAT',zlib.compress(bytes([0,255,0,0,255])))+png_chunk(b'IEND',b'')
        saved=self.post(admin,'/settings',**dict(fields,logo=(io.BytesIO(logo),'logo.png')))
        self.assertEqual(saved.status_code,302,saved.get_data(as_text=True))
        self.assertIn(b'Lakeside &amp; Pines',guest.get('/guide').data)
        self.assertIn(b'555-0100',guest.get('/guide').data)
        self.assertIn(b'office@example.test',guest.get('/guide').data)
        self.assertIn(b'/branding/logo.png',guest.get('/guide').data)
        image=guest.get('/branding/logo.png')
        self.assertEqual(image.mimetype,'image/png')
        self.assertEqual(image.data,normalize_logo(logo))
        self.assertNotIn(b'metadata',image.data)
        self.assertIn(b'#234b36',guest.get('/branding.css').data)
        self.assertIn(b'https://guide.example.test/guide',admin.get('/settings').data)
        self.assertEqual(self.post(admin,'/settings',**fields).status_code,409)
        self.assertEqual(self.post(admin,'/settings',**dict(fields,version='1',name='New name')).status_code,302)
        restarted=create_app(self.config).test_client()
        self.assertIn(b'New name',restarted.get('/guide').data)
        self.assertEqual(restarted.get('/branding/logo.png').data,image.data)
        self.assertEqual(self.post(admin,'/settings',**dict(fields,version='2',remove_logo='1')).status_code,302)
        self.assertEqual(guest.get('/branding/logo.png').status_code,404)
        self.assertIn(b'branding.updated',self.owner.get('/team/activity').data)

@unittest.skipUnless(os.getenv('TEST_POSTGRES_URL'),'Dedicated PostgreSQL CI database required')
class PostgreSQLTeamTests(TeamTests):
    def setUp(self):
        self.config=dict(TESTING=True,DATABASE_URL=os.environ['TEST_POSTGRES_URL'],
                         SECRET_KEY='s'*48,BOOTSTRAP='t'*48,SESSION_COOKIE_SECURE=False)
        self.initialize()
