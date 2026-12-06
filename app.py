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

PAGE_START = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} | {{ brand }}</title>
<link rel="stylesheet" href="/static/guide.css"></head>
<body class="{{ layout }}"><a class="skip-link" href="#main">Skip to content</a>
<header class="masthead"><div class="masthead-inner">
<a class="identity" href="/"><span class="trail-mark" aria-hidden="true"></span>{{ brand }}</a>
<span class="masthead-label">{{ edition }}</span>
</div></header><main id="main" class="page">"""
PAGE_END = """</main><footer class="site-footer"><span>Developed by Mad Mallard Solutions · <a href="/license">MIT License</a></span></footer></body></html>"""

def render_page(title, brand, edition, layout, body, **kwargs):
    return render_template_string(PAGE_START + body + PAGE_END, title=title,
                                  brand=brand, edition=edition, layout=layout, **kwargs)

def license_page():
    return render_page('License', 'Campground Guide', 'About this software', 'staff',
        '<section class="work-sheet"><h1>MIT License</h1><p>See the license distributed with the source code for the complete copyright notice and permission terms.</p><p><a href="https://github.com/drakeg/madmallard-campground-guide/blob/main/LICENSE">Read the full license</a></p></section>')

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
        campground = db().execute('SELECT name FROM campground WHERE id=1').fetchone()
        brand = campground['name'] if campground else 'Campground Guide'
        return render_page(title, brand, 'Staff workspace', 'staff',
            '<section class="work-sheet"><p class="section-label">Campground management</p><h1>{{title}}</h1>'+body+'</section>', **kwargs)
    app.add_url_rule('/license', 'license', license_page)
    def form(setup=False,error=''):
        return page('Set up your campground' if setup else 'Sign in','''<p class="intro">{{'Create the first Owner account using your installation token.' if setup else 'Access your campground’s staff workspace.'}}</p>{% if error %}<p class="notice" role="alert">{{error}}</p>{% endif %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">{% if setup %}<label>Campground name<input name="name" required maxlength="120"></label><label>Installation token<input name="token" type="password" autocomplete="off" required></label>{% endif %}<label>Email<input name="email" type="email" required autocomplete="username"></label><label>Password<input name="password" type="password" maxlength="128" required autocomplete="{{'new-password' if setup else 'current-password'}}"></label><button>{{'Create Owner' if setup else 'Sign in'}}</button></form>''',setup=setup,error=error)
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
        return page(name,'<p class="intro">Welcome to your staff workspace.</p><dl class="staff-summary"><div><dt>Signed in as</dt><dd>{{g.user.email}}</dd></div><div><dt>Access level</dt><dd>{{g.user.role|capitalize}}</dd></div></dl><p class="notice">Your installation is ready. Team and publishing tools are still in development.</p><form method="post" action="/logout"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Sign out</button></form>')
    return app


# Vercel requires a top-level Flask instance. Keep the hosted preview strictly
# stateless until a durable database and secure deployment model are available.
# Docker and local operators explicitly use app:create_app().
app = Flask(__name__)
app.add_url_rule('/license', 'license', license_page)

@app.get('/')
@app.get('/guide')
def hosted_preview():
    return render_page('Your stay', 'Pine Hollow Campground', 'Guest field guide', 'guest', """
<section class="guest-intro" aria-labelledby="welcome">
<div class="welcome-copy"><p class="section-label">Your stay, at a glance</p>
<h1 id="welcome">Welcome to<br>Pine Hollow.</h1>
<p class="intro">Get settled, find the office, and know what to do before you head home.</p>
<p class="demo-label">Read-only preview · fictional campground</p></div>
<div class="trail-illustration" aria-hidden="true"><svg viewBox="0 0 340 200" xmlns="http://www.w3.org/2000/svg">
<g fill="none" stroke="currentColor" stroke-width="1.5">
<path d="M0 150Q68 65 130 120T255 85T340 105M0 164Q68 79 130 134T255 99T340 119M0 178Q68 93 130 148T255 113T340 133M0 192Q68 107 130 162T255 127T340 147"/>
<path d="M22 115L90 29l68 86M64 62l26 11 23-15M130 100l54-64 50 64M170 52l14 12 14-11"/>
<path d="M246 88V31m-21 39 21-39 21 39zm-26 18 26-43 26 43zM295 105V49m-19 35 19-35 19 35zm-24 21 24-43 24 43z"/>
<path d="M52 188c36-36 67-8 92-34s-10-48 31-60" stroke-dasharray="4 6" stroke-width="3"/>
</g></svg><span>Make yourself at home.</span></div></section>
<nav class="quick-nav" aria-label="Guide sections"><a href="#office">Office hours</a><a href="#arrival">Arrival</a><a href="#checkout">Checkout</a></nav>
<section class="guide-sheet" aria-label="Stay essentials">
<article id="office" class="guide-row"><div><h2>Office hours</h2><p>Visit the campground office for assistance.</p></div><div class="time-value">8 AM – 6 PM<span>Every day</span></div></article>
<article id="arrival" class="guide-row"><div><h2>Arrival &amp; check-in</h2><p>Check in at the office before proceeding to your assigned site.</p></div><span class="waypoint" aria-hidden="true">→</span></article>
<article id="checkout" class="guide-row"><div><h2>Checkout</h2><p>Please leave your site clean before departing.</p></div><div class="time-value">11 AM<span>Departure time</span></div></article></section>
<aside class="preview-note"><strong>About this demonstration</strong><p>Staff setup, publishing and account management require a persistent installation. This preview stores no accounts or guest data.</p></aside>
""")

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
    response.headers['Content-Security-Policy'] = "default-src 'none'; style-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    return response
