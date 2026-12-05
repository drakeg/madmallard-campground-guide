import os
import hmac
import secrets
import sqlite3
import time
import click
from pathlib import Path
from contextlib import closing
from flask import Flask, request, session, g, abort, redirect, render_template_string
from werkzeug.security import generate_password_hash, check_password_hash

def create_app(config=None):
    app = Flask(__name__)
    app.config.update(SECRET_KEY=os.getenv('GUIDE_SECRET'), DATABASE=os.getenv('GUIDE_DB','data/guide.sqlite3'), BOOTSTRAP=os.getenv('GUIDE_BOOTSTRAP'), SESSION_COOKIE_SECURE=os.getenv('GUIDE_SECURE_COOKIE','1')=='1', SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', MAX_CONTENT_LENGTH=65536)
    app.config.update(config or {})
    if len(app.config['SECRET_KEY'] or '') < 32:
        raise RuntimeError('Set GUIDE_SECRET to a random secret of at least 32 characters')
    path = Path(app.config['DATABASE'])
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS campground(id INTEGER PRIMARY KEY CHECK(id=1),name TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY, campground_id INTEGER NOT NULL REFERENCES campground(id), email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, version INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS login_budget(bucket TEXT PRIMARY KEY, window INTEGER NOT NULL, attempts INTEGER NOT NULL);
        CREATE UNIQUE INDEX IF NOT EXISTS owner_unique ON account(campground_id) WHERE role='owner';
        CREATE TABLE IF NOT EXISTS activity(id INTEGER PRIMARY KEY, event TEXT NOT NULL, actor INTEGER NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
        """)
    def db():
        if 'db' not in g:
            g.db=sqlite3.connect(path, timeout=10)
            g.db.row_factory=sqlite3.Row
            g.db.execute('PRAGMA foreign_keys=ON')
        return g.db
    def initialized():
        return db().execute('SELECT 1 FROM campground WHERE id=1').fetchone() is not None
    def consume_login_budget():
        # Shared SQLite budget across Gunicorn workers; no trust in forwarded headers.
        now = int(time.time())
        window = now // 60
        bucket = request.remote_addr or 'unknown'
        conn = db()
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute('DELETE FROM login_budget WHERE window < ?', (window-1,))
            conn.execute("""INSERT INTO login_budget VALUES(?,?,1)
                ON CONFLICT(bucket) DO UPDATE SET
                attempts=CASE WHEN window=excluded.window THEN attempts+1 ELSE 1 END,
                window=excluded.window""", (bucket,window))
            count = conn.execute('SELECT attempts FROM login_budget WHERE bucket=?',(bucket,)).fetchone()[0]
        return count <= 10

    @app.cli.command('recover-owner')
    @click.password_option(confirmation_prompt=True)
    def recover_owner(password):
        """Operator-only recovery through the trusted installation console."""
        if not 12 <= len(password) <= 128:
            raise click.ClickException('Password must be 12–128 characters.')
        hashed = generate_password_hash(password)
        conn = db()
        with conn:
            conn.execute('BEGIN IMMEDIATE')
            owner = conn.execute("SELECT id FROM account WHERE campground_id=1 AND role='owner' AND active=1").fetchone()
            if not owner:
                raise click.ClickException('No active Owner found; restore a verified backup.')
            conn.execute('UPDATE account SET password_hash=?, version=version+1 WHERE id=?',(hashed,owner['id']))
            conn.execute("INSERT INTO activity(event,actor) VALUES('owner.recovery',?)",(owner['id'],))
        click.echo('Owner recovery complete; existing sessions invalidated.')

    @app.teardown_appcontext
    def close(error):
        conn=g.pop('db',None)
        if conn is not None:
            conn.close()
    @app.before_request
    def guard():
        session.setdefault('csrf',secrets.token_urlsafe(32))
        if request.method=='POST' and not hmac.compare_digest(session['csrf'].encode(),request.form.get('csrf','').encode()):
            abort(400)
        g.user=None
        if session.get('uid'):
            g.user=db().execute('SELECT * FROM account WHERE id=? AND active=1 AND version=?',(session['uid'],session.get('version'))).fetchone()
            if g.user is None:
                session.clear()
    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"})
        return response
    def page(title,body,**kwargs):
        return render_template_string('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{{title}}</title><link rel="stylesheet" href="/static/guide.css"><header>Campground Guide · Mad Mallard Solutions</header><main><h1>{{title}}</h1>'+body+'</main></html>',title=title,**kwargs)
    def form(setup=False,error=''):
        return page('Set up your campground' if setup else 'Sign in','''{% if error %}<p role="alert">{{error}}</p>{% endif %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">{% if setup %}<label>Campground name<input name="name" required maxlength="120"></label><label>Installation token<input name="token" type="password" required></label>{% endif %}<label>Email<input name="email" type="email" required autocomplete="username"></label><label>Password<input name="password" type="password" required autocomplete="{{'new-password' if setup else 'current-password'}}"></label><button>{{'Create Owner' if setup else 'Sign in'}}</button></form>''',setup=setup,error=error)
    @app.get('/health')
    def health():
        db().execute('SELECT 1').fetchone()
        return {'status':'ok'}
    @app.route('/setup',methods=['GET','POST'])
    def setup():
        if initialized():
            abort(404)
        if request.method=='GET':
            return form(True)
        token=app.config['BOOTSTRAP'] or ''
        if len(token)<32 or not hmac.compare_digest(token.encode(),request.form.get('token','').encode()):
            abort(403)
        name=request.form.get('name','').strip()
        email=request.form.get('email','').strip().lower()
        password=request.form.get('password','')
        if not name or len(name)>120 or '@' not in email or len(email)>254 or not 12<=len(password)<=128:
            return form(True,'Enter a valid campground, email and 12–128 character password.'),400
        hashed=generate_password_hash(password)
        conn=db()
        conn.execute('BEGIN IMMEDIATE')
        if initialized():
            conn.rollback()
            abort(404)
        conn.execute('INSERT INTO campground VALUES(1,?)',(name,))
        cursor=conn.execute("INSERT INTO account(campground_id,email,password_hash,role) VALUES(1,?,?,'owner')",(email,hashed))
        conn.execute("INSERT INTO activity(event,actor) VALUES('installation.setup',?)",(cursor.lastrowid,))
        conn.commit()
        session.clear()
        return redirect('/login')
    @app.route('/login',methods=['GET','POST'])
    def login():
        if not initialized():
            return redirect('/setup')
        if request.method=='GET':
            return form()
        if not consume_login_budget():
            return form(error='Too many sign-in attempts. Try again in one minute.'),429,{'Retry-After':'60'}
        user=db().execute('SELECT * FROM account WHERE email=? AND active=1',(request.form.get('email','').strip().lower(),)).fetchone()
        password=request.form.get('password','')
        if user and len(password)<=128 and check_password_hash(user['password_hash'],password):
            session.clear()
            session.update(uid=user['id'],version=user['version'])
            return redirect('/')
        return form(error='Invalid email or password.'),401
    @app.post('/logout')
    def logout():
        session.clear()
        return redirect('/login')
    @app.get('/')
    def dashboard():
        if g.user is None:
            return redirect('/login')
        name=db().execute('SELECT name FROM campground WHERE id=?',(g.user['campground_id'],)).fetchone()['name']
        return page(name,'<p>Signed in as {{g.user.email}} · {{g.user.role}}</p><p>Installation ready. Team and publishing tools are not yet implemented.</p><form method="post" action="/logout"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Sign out</button></form>')
    return app


# Vercel requires a top-level Flask instance. Keep the hosted preview strictly
# stateless until a durable database and secure deployment model are available.
# Docker and local operators explicitly use app:create_app().
app = Flask(__name__, static_folder=None)

@app.get('/')
@app.get('/guide')
def hosted_preview():
    return render_template_string("""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Pine Hollow Demo | Campground Guide</title></head>
<body style="margin:0;background:#f4f0e6;color:#173b32;font-family:system-ui,sans-serif">
<header style="background:#173b32;color:white;padding:1rem">Mad Mallard Campground Guide</header>
<main style="max-width:42rem;margin:auto;padding:1.5rem">
<p><strong>Read-only product preview · fictional campground</strong></p>
<h1>Welcome to Pine Hollow</h1>
<h2>Office hours</h2><p>Daily, 8 AM–6 PM</p>
<h2>Arrival</h2><p>Check in at the office before proceeding to your assigned site.</p>
<h2>Checkout</h2><p>11 AM. Please leave your site clean.</p>
<p>Staff setup, publishing and account management require a persistent installation.
This preview stores no accounts or guest data.</p>
</main></body></html>""")

@app.get('/health')
def hosted_preview_health():
    return {'status': 'ok', 'mode': 'read-only-preview', 'persistent_storage': False}

@app.route('/setup', methods=['GET', 'POST'])
@app.route('/login', methods=['GET', 'POST'])
def hosted_preview_unavailable():
    return {'error': 'Staff access requires a persistent campground installation.'}, 503

@app.after_request
def hosted_preview_headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['Content-Security-Policy'] = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    return response
