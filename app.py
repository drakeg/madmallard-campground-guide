import os
import base64
from branding import DEFAULT_ACCENT, MAX_LOGO, accent_color, public_origin, normalize_logo
import hmac
import hashlib
import json
import secrets
import time
import click
from database import Database
from flask import Flask, Response, request, session, g, abort, redirect, render_template_string
from werkzeug.security import generate_password_hash, check_password_hash

PAGE_START = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ title }} | {{ brand }}</title>
<link rel="stylesheet" href="/static/guide.css">{% if styled %}<link rel="stylesheet" href="/branding.css">{% endif %}</head>
<body class="{{ layout }}"><a class="skip-link" href="#main">Skip to content</a>
<header class="masthead"><div class="masthead-inner">
<a class="identity" href="{{ '/guide' if layout == 'guest' else '/' }}">{% if has_logo %}<img class="brand-logo" src="/branding/logo.png" alt="">{% else %}<span class="trail-mark" aria-hidden="true"></span>{% endif %}{{ brand }}</a>
<span class="masthead-label">{{ edition }}</span>
</div></header><main id="main" class="page">"""
PAGE_END = """</main><footer class="site-footer"><span>Developed by Mad Mallard Solutions · <a href="/license">MIT License</a></span></footer></body></html>"""

def render_page(title, brand, edition, layout, body, **kwargs):
    return render_template_string(PAGE_START + body + PAGE_END, title=title,
                                  brand=brand, edition=edition, layout=layout, **kwargs)

def license_page():
    return render_page('License', 'Campground Guide', 'About this software', 'staff',
        '<section class="work-sheet"><h1>MIT License</h1><p>See the license distributed with the source code for the complete copyright notice and permission terms.</p><p><a href="https://github.com/drakeg/madmallard-campground-guide/blob/main/LICENSE">Read the full license</a></p></section>')

def create_app(config=None, instance=None):
    app = instance if instance is not None else Flask(__name__)
    app.config.update(SECRET_KEY=os.getenv('GUIDE_SECRET'), DATABASE=os.getenv('GUIDE_DB','data/guide.sqlite3'), BOOTSTRAP=os.getenv('GUIDE_BOOTSTRAP'), SESSION_COOKIE_SECURE=os.getenv('GUIDE_SECURE_COOKIE','1')=='1', SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', MAX_CONTENT_LENGTH=196608)
    app.config['DATABASE_URL'] = os.getenv('GUIDE_DATABASE_URL') or None
    app.config.update(config or {})
    if len(app.config['SECRET_KEY'] or '') < 32:
        raise RuntimeError('Set GUIDE_SECRET to a random secret of at least 32 characters')
    store = Database(app.config['DATABASE'], app.config['DATABASE_URL'])
    store.initialize()
    def db():
        if 'db' not in g:
            g.db = store.connect()
        return g.db
    def execute(sql, params=()):
        return store.execute(db(), sql, params)
    def initialized():
        return execute('SELECT 1 FROM campground WHERE id=1').fetchone() is not None
    def consume_login_budget():
        # Shared database budget across Gunicorn workers; no trust in forwarded headers.
        now = int(time.time())
        window = now // 60
        bucket = request.remote_addr or 'unknown'
        conn = db()
        with store.write(conn):
            execute('DELETE FROM login_budget WHERE "window" < ?', (window-1,))
            execute("""INSERT INTO login_budget VALUES(?,?,1)
                ON CONFLICT(bucket) DO UPDATE SET
                attempts=CASE WHEN login_budget."window"=excluded."window" THEN login_budget.attempts+1 ELSE 1 END,
                "window"=excluded."window"
                """, (bucket,window))
            count = execute('SELECT attempts FROM login_budget WHERE bucket=?',(bucket,)).fetchone()['attempts']
        return count <= 10

    @app.cli.command('recover-owner')
    @click.password_option(confirmation_prompt=True)
    def recover_owner(password):
        """Operator-only recovery through the trusted installation console."""
        if not 12 <= len(password) <= 128:
            raise click.ClickException('Password must be 12–128 characters.')
        hashed = generate_password_hash(password)
        conn = db()
        with store.write(conn):
            owner = execute("SELECT id FROM account WHERE campground_id=1 AND role='owner' AND active=1").fetchone()
            if not owner:
                raise click.ClickException('No active Owner found; restore a verified backup.')
            execute('UPDATE account SET password_hash=?, version=version+1 WHERE id=?',(hashed,owner['id']))
            execute("INSERT INTO activity(event,actor) VALUES('owner.recovery',?)",(owner['id'],))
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
            g.user=execute('SELECT * FROM account WHERE id=? AND active=1 AND version=?',(session['uid'],session.get('version'))).fetchone()
            if g.user is None:
                session.clear()
                session['csrf'] = secrets.token_urlsafe(32)
    @app.after_request
    def headers(response):
        response.headers.update({'Cache-Control':'no-store','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'self'; style-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"})
        return response
    def identity_settings():
        row=execute('SELECT accent, phone, contact_email, origin, version, logo IS NOT NULL AS has_logo FROM branding WHERE campground_id=1').fetchone()
        return dict(row) if row else dict(accent=DEFAULT_ACCENT,phone='',contact_email='',origin='',version=0,has_logo=False)

    def page(title,body,**kwargs):
        campground = execute('SELECT name FROM campground WHERE id=1').fetchone()
        brand = campground['name'] if campground else 'Campground Guide'
        return render_page(title, brand, 'Staff workspace', 'staff',
            '<section class="work-sheet"><p class="section-label">Campground management</p><h1>{{title}}</h1>'+body+'</section>', styled=bool(campground), has_logo=identity_settings()['has_logo'], **kwargs)
    @app.get('/license')
    def installed_license():
        return page('License','<p>MIT License. See the <a href="https://github.com/drakeg/madmallard-campground-guide/blob/main/LICENSE">complete license</a> for copyright and permission terms.</p>')

    def form(setup=False,error=''):
        return page('Set up your campground' if setup else 'Sign in','''<p class="intro">{{'Create the first Owner account using your installation token.' if setup else 'Access your campground’s staff workspace.'}}</p>{% if error %}<p class="notice" role="alert">{{error}}</p>{% endif %}<form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">{% if setup %}<label>Campground name<input name="name" required maxlength="120"></label><label>Installation token<input name="token" type="password" autocomplete="off" required></label>{% endif %}<label>Email<input name="email" type="email" required autocomplete="username"></label><label>Password<input name="password" type="password" maxlength="128" required autocomplete="{{'new-password' if setup else 'current-password'}}"></label><button>{{'Create Owner' if setup else 'Sign in'}}</button></form>{% if not setup %}<p><a href="/join">Accept a staff invitation</a></p>{% endif %}''',setup=setup,error=error)
    @app.get('/health')
    def health():
        execute('SELECT 1').fetchone()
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
        with store.write(conn):
            if initialized():
                abort(404)
            execute('INSERT INTO campground VALUES(1,?)',(name,))
            owner = execute("INSERT INTO account(campground_id,email,password_hash,role) VALUES(1,?,?,'owner') RETURNING id",(email,hashed)).fetchone()
            execute("INSERT INTO activity(event,actor) VALUES('installation.setup',?)",(owner['id'],))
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
        user=execute('SELECT * FROM account WHERE email=? AND active=1',(request.form.get('email','').strip().lower(),)).fetchone()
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

    roles = {'admin': 'Administrator', 'editor': 'Guide editor', 'frontdesk': 'Front desk'}
    def current_actor(*allowed):
        # Re-read inside the transaction for every privileged mutation.
        if g.user is None:
            abort(403)
        actor = execute('SELECT * FROM account WHERE id=? AND campground_id=1 AND active=1 AND version=?',
                        (g.user['id'], g.user['version'])).fetchone()
        if not actor or actor['role'] not in allowed:
            abort(403)
        return actor

    def manageable_roles(actor):
        return tuple(roles) if actor['role']=='owner' else ('editor','frontdesk')

    def audit(event, actor, target):
        execute('INSERT INTO activity(event,actor) VALUES(?,?)', (f'{event}:{target}', actor['id']))

    def valid_email(email):
        return 3 <= len(email) <= 254 and email.count('@') == 1 and all(email.split('@')) and not any(c.isspace() for c in email)

    @app.get('/team')
    def team():
        actor = current_actor('owner','admin')
        members = execute('SELECT id,email,role,active FROM account WHERE campground_id=1 ORDER BY email').fetchall()
        invites = execute('SELECT id,email,role,expires FROM invitation WHERE revoked=0 AND used=0 AND expires>? ORDER BY email',
                          (int(time.time()),)).fetchall()
        return page('Team', """
        <p><a href="/">Staff workspace</a> / Team</p>
        <h2>Invite a staff member</h2>
        <form method="post" action="/team/invite">
          <input type="hidden" name="csrf" value="{{session.csrf}}">
          <label>Email<input type="email" name="email" maxlength="254" required></label>
          <label>Role<select name="role">{% for role in allowed %}<option value="{{role}}">{{roles[role]}}</option>{% endfor %}</select></label>
          <button>Create invitation</button>
        </form>
        <h2 class="team-heading">Staff accounts</h2>
        {% for member in members %}
        <article class="team-row"><strong>{{member.email}}</strong>
          <p>{{roles.get(member.role,'Owner')}} · {{'Active' if member.active else 'Inactive'}}</p>
          {% if member.role in allowed %}
          <form method="post" action="/team/member/{{member.id}}">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <label>Role<select name="role">{% for role in allowed %}<option value="{{role}}" {% if role==member.role %}selected{% endif %}>{{roles[role]}}</option>{% endfor %}</select></label>
            <label>Status<select name="active"><option value="1" {% if member.active %}selected{% endif %}>Active</option><option value="0" {% if not member.active %}selected{% endif %}>Inactive</option></select></label>
            <button>Save access</button>
          </form>{% endif %}
          {% if actor.role=='owner' and member.role=='admin' and member.active %}
          <form method="post" action="/team/transfer/{{member.id}}">
            <input type="hidden" name="csrf" value="{{session.csrf}}">
            <label>Your password<input name="password" type="password" autocomplete="current-password" maxlength="128" required></label>
            <button>Transfer ownership to this administrator</button>
          </form>{% endif %}
        </article>{% endfor %}
        <h2 class="team-heading">Pending invitations</h2>
        {% for invite in invites %}<article class="team-row"><strong>{{invite.email}}</strong><p>{{roles[invite.role]}}</p>
          {% if invite.role in allowed %}<form method="post" action="/team/invite/{{invite.id}}/revoke"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Revoke invitation</button></form>{% endif %}
        </article>{% else %}<p>No pending invitations.</p>{% endfor %}
        {% if actor.role=='owner' %}<p><a href="/team/activity">View activity log</a></p>{% endif %}
        """, actor=actor, members=members, invites=invites, allowed=manageable_roles(actor), roles=roles)

    @app.post('/team/invite')
    def invite():
        current_actor('owner','admin')
        email=request.form.get('email','').strip().lower()
        role=request.form.get('role','')
        if not valid_email(email):
            abort(400)
        code=secrets.token_urlsafe(32)
        digest=hashlib.sha256(code.encode()).hexdigest()
        with store.write(db()):
            actor=current_actor('owner','admin')
            if role not in manageable_roles(actor):
                abort(403)
            if execute('SELECT 1 FROM account WHERE email=?',(email,)).fetchone():
                abort(409)
            # An administrator cannot replace an owner's administrator invitation.
            pending=execute('SELECT role FROM invitation WHERE email=? AND used=0 AND revoked=0 AND expires>?',
                            (email,int(time.time()))).fetchall()
            if any(row['role'] not in manageable_roles(actor) for row in pending):
                abort(403)
            execute('UPDATE invitation SET revoked=1 WHERE email=? AND used=0',(email,))
            row=execute('INSERT INTO invitation(email,role,digest,expires,issuer) VALUES(?,?,?,?,?) RETURNING id',
                        (email,role,digest,int(time.time())+48*3600,actor['id'])).fetchone()
            audit('invite.created',actor,row['id'])
        return page('Invitation created', """
        <p>Share this one-time code privately with {{email}}. It expires in 48 hours and cannot be retrieved later.</p>
        <label>Invitation code<input readonly value="{{code}}"></label>
        <p>Ask the recipient to open <a href="/join">/join</a> on this installation and enter the code with their chosen password.</p>
        <p><a href="/team">Return to team</a></p>
        """, email=email, code=code)

    @app.route('/join',methods=['GET','POST'])
    def join():
        if request.method=='GET':
            return page('Accept invitation', """
            <form method="post"><input type="hidden" name="csrf" value="{{session.csrf}}">
            <label>Invitation code<input name="code" maxlength="128" required autocomplete="off"></label>
            <label>Choose password<input name="password" type="password" minlength="12" maxlength="128" autocomplete="new-password" required></label>
            <button>Create account</button></form><p><a href="/login">Already have an account? Sign in</a></p>""")
        if g.user is not None:
            abort(409)
        code=request.form.get('code','')
        password=request.form.get('password','')
        if not 1<=len(code)<=128 or not 12<=len(password)<=128:
            abort(400)
        digest=hashlib.sha256(code.encode()).hexdigest()
        # Avoid expensive hashing for arbitrary invalid tokens.
        if not execute('SELECT 1 FROM invitation WHERE digest=? AND used=0 AND revoked=0 AND expires>?',
                       (digest,int(time.time()))).fetchone():
            abort(404)
        hashed=generate_password_hash(password)
        with store.write(db()):
            row=execute('SELECT * FROM invitation WHERE digest=? AND used=0 AND revoked=0 AND expires>?',
                        (digest,int(time.time()))).fetchone()
            if not row:
                abort(404)
            if execute('SELECT 1 FROM account WHERE email=?',(row['email'],)).fetchone():
                abort(409)
            member=execute('INSERT INTO account(campground_id,email,password_hash,role) VALUES(1,?,?,?) RETURNING id',
                           (row['email'],hashed,row['role'])).fetchone()
            execute('UPDATE invitation SET used=1 WHERE id=?',(row['id'],))
            audit('invite.accepted',member, row['id'])
        session.clear()
        return redirect('/login')

    @app.post('/team/invite/<int:invite_id>/revoke')
    def revoke_invite(invite_id):
        with store.write(db()):
            actor=current_actor('owner','admin')
            row=execute('SELECT * FROM invitation WHERE id=? AND used=0 AND revoked=0',(invite_id,)).fetchone()
            if not row:
                abort(404)
            if row['role'] not in manageable_roles(actor):
                abort(403)
            execute('UPDATE invitation SET revoked=1 WHERE id=?',(invite_id,))
            audit('invite.revoked',actor,invite_id)
        return redirect('/team')

    @app.post('/team/member/<int:member_id>')
    def update_member(member_id):
        role=request.form.get('role','')
        active=request.form.get('active','')
        if active not in ('0','1'):
            abort(400)
        with store.write(db()):
            actor=current_actor('owner','admin')
            member=execute('SELECT * FROM account WHERE id=? AND campground_id=1',(member_id,)).fetchone()
            if not member:
                abort(404)
            allowed=manageable_roles(actor)
            if member['role'] not in allowed or role not in allowed or member_id==actor['id']:
                abort(403)
            if member['role']!=role or member['active']!=int(active):
                execute('UPDATE account SET role=?,active=?,version=version+1 WHERE id=?',(role,int(active),member_id))
                execute('UPDATE invitation SET revoked=1 WHERE issuer=? AND used=0',(member_id,))
                audit('member.access_changed',actor,member_id)
        return redirect('/team')

    @app.post('/team/transfer/<int:member_id>')
    def transfer(member_id):
        actor=current_actor('owner')
        password=request.form.get('password','')
        if not 1<=len(password)<=128 or not consume_login_budget():
            abort(429)
        if not check_password_hash(actor['password_hash'],password):
            abort(403)
        with store.write(db()):
            actor=current_actor('owner')
            member=execute("SELECT id FROM account WHERE id=? AND campground_id=1 AND role='admin' AND active=1",
                           (member_id,)).fetchone()
            if not member:
                abort(400)
            execute("UPDATE account SET role='admin',version=version+1 WHERE id=?",(actor['id'],))
            execute("UPDATE account SET role='owner',version=version+1 WHERE id=?",(member_id,))
            execute("UPDATE invitation SET revoked=1 WHERE issuer=? AND used=0",(actor['id'],))
            audit('owner.transferred',actor,member_id)
        session.clear()
        return redirect('/login')

    @app.get('/team/activity')
    def activity():
        current_actor('owner')
        events=execute('SELECT activity.event,activity.created,account.email FROM activity LEFT JOIN account ON account.id=activity.actor ORDER BY activity.id DESC LIMIT 100').fetchall()
        return page('Activity log', """<p><a href="/team">Return to team</a></p>
        {% for event in events %}<article class="team-row"><strong>{{event.event}}</strong><p>{{event.email or 'Unknown account'}} · {{event.created}}</p></article>{% else %}<p>No events.</p>{% endfor %}""", events=events)



    @app.get('/branding.css')
    def branding_styles():
        color=identity_settings()['accent']
        try:
            color=accent_color(color)
        except ValueError:
            color=DEFAULT_ACCENT
        return Response(':root { --accent: '+color+'; }', mimetype='text/css')

    @app.get('/branding/logo.png')
    def branding_logo():
        row=execute('SELECT logo FROM branding WHERE campground_id=1').fetchone()
        if not row or not row['logo']:
            abort(404)
        return Response(base64.b64decode(row['logo']), mimetype='image/png')

    def branding_form(error=None, status=200):
        settings=identity_settings()
        campground=execute('SELECT name FROM campground WHERE id=1').fetchone()
        return page('Campground settings', """
        <p><a href="/">Staff workspace</a> / Campground settings</p>
        <p>Changes here are immediately public, including on an already published guide. Guest section drafts are unchanged.</p>
        {% if error %}<p class="notice" role="alert">{{error}}</p>{% endif %}
        <form method="post" enctype="multipart/form-data">
          <input type="hidden" name="csrf" value="{{session.csrf}}">
          <input type="hidden" name="version" value="{{settings.version}}">
          <label>Campground name<input name="name" maxlength="120" value="{{name}}" required></label>
          <label>Accent color<input name="accent" type="color" value="{{settings.accent}}"></label>
          <p>Choose a dark accent so links and buttons remain readable.</p>
          {% if settings.has_logo %}<img class="settings-logo" src="/branding/logo.png" alt="Current campground logo">
          <label class="check-label"><input type="checkbox" name="remove_logo" value="1"> Remove current logo</label>{% endif %}
          <label>Upload logo<input name="logo" type="file" accept="image/png"></label>
          <p>Optional RGB/RGBA PNG, up to 800 × 400 pixels and 128 KiB. Leave blank to keep the current logo.</p>
          <label>Public office phone<input name="phone" type="tel" value="{{settings.phone}}" maxlength="60"></label>
          <label>Public office email<input name="contact_email" type="email" value="{{settings.contact_email}}" maxlength="254"></label>
          <label>Public website origin<input name="origin" type="url" value="{{settings.origin}}" maxlength="300" placeholder="https://guide.example.com"></label>
          <p>Use the address guests can reach. The guide stays at /guide. Leave blank until the public address is known.</p>
          {% if settings.origin %}<p>Guest guide address: <a href="{{settings.origin}}/guide">{{settings.origin}}/guide</a></p>{% endif %}
          <button>Save public settings</button>
        </form>""", name=campground['name'],settings=settings,error=error),status

    @app.route('/settings', methods=['GET','POST'])
    def settings():
        current_actor('owner','admin')
        if request.method=='GET':
            return branding_form()
        name=request.form.get('name','').strip()
        phone=request.form.get('phone','').strip()
        email=request.form.get('contact_email','').strip()
        upload=request.files.get('logo')
        remove=request.form.get('remove_logo')=='1'
        try:
            if not name or len(name)>120 or len(phone)>60 or (email and not valid_email(email)):
                raise ValueError('Enter a campground name and valid public contact details.')
            if any(ord(c)<32 for c in name+phone+email):
                raise ValueError('Contact fields and name must be single-line text.')
            accent=accent_color(request.form.get('accent',''))
            origin=public_origin(request.form.get('origin','').strip())
            if remove and upload and upload.filename:
                raise ValueError('Choose either replacement or removal, not both.')
            new_logo=base64.b64encode(normalize_logo(upload.stream.read(MAX_LOGO+1))).decode('ascii') if upload and upload.filename else None
        except ValueError as exc:
            return branding_form(str(exc),400)
        with store.write(db()):
            actor=current_actor('owner','admin')
            old=execute('SELECT version,logo FROM branding WHERE campground_id=1').fetchone()
            version=old['version'] if old else 0
            if request.form.get('version','')!=str(version):
                return branding_form('Settings changed since you opened this page. Review the latest values and try again.',409)
            logo=None if remove else new_logo if new_logo is not None else old['logo'] if old else None
            execute('UPDATE campground SET name=? WHERE id=1',(name,))
            execute('INSERT INTO branding(campground_id,accent,phone,contact_email,origin,logo,version) VALUES(1,?,?,?,?,?,1) ON CONFLICT(campground_id) DO UPDATE SET accent=excluded.accent, phone=excluded.phone, contact_email=excluded.contact_email, origin=excluded.origin, logo=excluded.logo, version=branding.version+1',
                    (accent,phone,email,origin,logo))
            audit('branding.updated',actor,1)
        return redirect('/settings')

    sections = {'office':'Office hours', 'arrival':'Arrival and check-in',
                'checkout':'Checkout', 'amenities':'Amenities', 'rules':'Campground rules',
                'assistance':'Help and contacts'}

    def editable(actor, key):
        return key in sections and (actor['role'] in ('owner','admin','editor')
                                    or (actor['role']=='frontdesk' and key in ('office','arrival')))

    def draft_sections():
        rows=execute('SELECT section,body,version FROM guide_draft').fetchall()
        values={row['section']:row for row in rows}
        return [{'key':key,'title':title,'body':values[key]['body'] if key in values else '',
                 'version':values[key]['version'] if key in values else 0}
                for key,title in sections.items()]

    def draft_snapshot():
        return json.dumps({row['key']:row['body'] for row in draft_sections()}, ensure_ascii=False)

    def snapshot_digest(snapshot):
        return hashlib.sha256(snapshot.encode()).hexdigest()

    def display_guide(content, preview=False, snapshot=None, can_publish=False):
        campground=execute('SELECT name FROM campground WHERE id=1').fetchone()
        identity=identity_settings()
        return render_page('Your stay', campground['name'], 'Guest field guide', 'guest', """
        {% if preview %}<p class="notice">Draft preview — not visible to guests. <a href="/content">Return to editing</a></p>{% endif %}
        <section><h1>Welcome to {{brand}}.</h1></section>
        {% if entries %}<nav class="quick-nav" aria-label="Guide sections">{% for item in entries %}<a href="#{{item.key}}">{{item.title}}</a>{% endfor %}</nav>
        <section class="guide-sheet">{% for item in entries %}<article class="guide-row" id="{{item.key}}"><div><h2>{{item.title}}</h2><p class="guide-copy">{{item.body}}</p></div></article>{% endfor %}</section>
        {% else %}<p class="intro">Guest information is not available yet. Please contact the campground office.</p>{% endif %}
        {% if identity.phone or identity.contact_email %}<aside class="contact-panel"><h2>Contact the office</h2>{% if identity.phone %}<p>{{identity.phone}}</p>{% endif %}{% if identity.contact_email %}<p>{{identity.contact_email}}</p>{% endif %}</aside>{% endif %}
        {% if preview and can_publish and entries %}<form method="post" action="/content/publish">
        <input type="hidden" name="csrf" value="{{session.csrf}}">
        <input type="hidden" name="snapshot" value="{{snapshot}}">
        <p>Publishing replaces the current public guide with this preview.</p><button>Publish guest guide</button></form>{% endif %}
        """, entries=[dict(key=key,title=title,body=content[key]) for key,title in sections.items() if content.get(key)],
            preview=preview, snapshot=snapshot, can_publish=can_publish, identity=identity, styled=True, has_logo=identity['has_logo'])

    @app.get('/guide')
    def guest_guide():
        if not initialized():
            abort(404)
        publication=execute('SELECT payload FROM guide_publication ORDER BY id DESC LIMIT 1').fetchone()
        return display_guide(json.loads(publication['payload']) if publication else {})

    @app.get('/content')
    def content():
        actor=current_actor('owner','admin','editor','frontdesk')
        rows=draft_sections()
        return page('Guest guide', """
        <p><a href="/">Staff workspace</a> / Guest guide</p>
        <p>Write information intended for guests. Do not include passwords, private access codes or other staff-only information.</p>
        <p><a href="/content/preview">Preview draft</a> · <a href="/guide">View published guide</a></p>
        {% for row in rows %}<article class="team-row"><h2>{{row.title}}</h2>
        {% if row.key in allowed %}<form method="post" action="/content/{{row.key}}">
          <input type="hidden" name="csrf" value="{{session.csrf}}">
          <input type="hidden" name="version" value="{{row.version}}">
          <label>Guest information<textarea name="body" rows="5" maxlength="4000">{{row.body}}</textarea></label>
          <button>Save {{row.title|lower}}</button>
        </form>{% else %}<p class="guide-copy">{{row.body or 'Not entered'}}</p><p>Read only</p>{% endif %}
        </article>{% endfor %}""", rows=rows, allowed=[key for key in sections if editable(actor,key)])

    @app.post('/content/<key>')
    def save_section(key):
        if key not in sections:
            abort(404)
        body=request.form.get('body','').strip()
        if len(body)>4000:
            abort(400)
        version=request.form.get('version','')
        with store.write(db()):
            actor=current_actor('owner','admin','editor','frontdesk')
            if not editable(actor,key):
                abort(403)
            row=execute('SELECT version FROM guide_draft WHERE section=?',(key,)).fetchone()
            current=row['version'] if row else 0
            if version!=str(current):
                return page('Draft changed','<p class="notice">Someone edited this section after you opened it. <a href="/content">Reload the guide</a> before saving again.</p>'),409
            execute('INSERT INTO guide_draft(section,body,version) VALUES(?,?,1) ON CONFLICT(section) DO UPDATE SET body=excluded.body, version=guide_draft.version+1',
                    (key,body))
            audit('guide.section_saved',actor,key)
        return redirect('/content')

    @app.get('/content/preview')
    def preview_guide():
        actor=current_actor('owner','admin','editor','frontdesk')
        snapshot=draft_snapshot()
        return display_guide(json.loads(snapshot),preview=True,snapshot=snapshot_digest(snapshot),
                             can_publish=actor['role'] in ('owner','admin'))

    @app.post('/content/publish')
    def publish_guide():
        with store.write(db()):
            actor=current_actor('owner','admin')
            snapshot=draft_snapshot()
            if not hmac.compare_digest(snapshot_digest(snapshot).encode(),request.form.get('snapshot','').encode()):
                return page('Draft changed','<p class="notice">The draft changed since you previewed it. <a href="/content/preview">Review the latest draft</a> before publishing.</p>'),409
            if not any(json.loads(snapshot).values()):
                abort(400)
            publication=execute('INSERT INTO guide_publication(payload,publisher) VALUES(?,?) RETURNING id',
                                (snapshot,actor['id'])).fetchone()
            audit('guide.published',actor,publication['id'])
        return redirect('/guide')

    @app.get('/')
    def dashboard():
        if g.user is None:
            return redirect('/login')
        name=execute('SELECT name FROM campground WHERE id=?',(g.user['campground_id'],)).fetchone()['name']
        return page(name,'<p class="intro">Welcome to your staff workspace.</p><dl class="staff-summary"><div><dt>Signed in as</dt><dd>{{g.user.email}}</dd></div><div><dt>Access level</dt><dd>{{g.user.role|capitalize}}</dd></div></dl><p><a href="/content">Edit guest guide</a> · <a href="/guide">View published guide</a></p>{% if g.user.role in ("owner","admin") %}<p><a href="/team">Manage staff and invitations</a> · <a href="/settings">Campground settings</a></p>{% endif %}<form method="post" action="/logout"><input type="hidden" name="csrf" value="{{session.csrf}}"><button>Sign out</button></form>')
    return app


# Keep a literal Flask entry point for Vercel discovery. A configured URL
# enables the real app; an unconfigured installation remains a read-only demo.
app = Flask(__name__)
if os.getenv('GUIDE_DATABASE_URL'):
    create_app(instance=app)
else:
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
