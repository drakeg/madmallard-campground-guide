import tempfile
import unittest
from pathlib import Path
from html.parser import HTMLParser
from app import app, create_app

class Landmarks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.parts = {'header': [], 'footer': []}
        self.current = None
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        if tag in self.parts:
            self.current = tag
    def handle_endtag(self, tag):
        if tag == self.current:
            self.current = None
    def handle_data(self, data):
        if self.current:
            self.parts[self.current].append(data)

class DesignTests(unittest.TestCase):
    def assert_identity(self, response, expected):
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        parts = Landmarks(html).parts
        self.assertIn(expected, ''.join(parts['header']))
        self.assertNotIn('Mad Mallard', ''.join(parts['header']))
        self.assertIn('Developed by Mad Mallard Solutions', ''.join(parts['footer']))
        self.assertIn('MIT License', ''.join(parts['footer']))
        self.assertIn('href="/static/guide.css"', html)
        self.assertIn('href="#main"', html)
    def test_hosted_preview(self):
        client = app.test_client()
        self.assert_identity(client.get('/'), 'Pine Hollow Campground')
        self.assertEqual(client.get('/static/guide.css').status_code, 200)
        self.assertEqual(client.get('/license').status_code, 200)
    def test_installed_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = create_app(dict(TESTING=True, DATABASE=str(Path(tmp)/'guide.db'), SECRET_KEY='s'*48, BOOTSTRAP='t'*48, SESSION_COOKIE_SECURE=False))
            client = local.test_client()
            self.assert_identity(client.get('/setup'), 'Campground Guide')
            with client.session_transaction() as sess:
                csrf = sess['csrf']
            result = client.post('/setup', data=dict(csrf=csrf, token='t'*48, name='Lake View & Woods', email='owner@example.test', password='fictional-password-123'))
            self.assertEqual(result.status_code, 302)
            self.assert_identity(client.get('/login'), 'Lake View & Woods')
            self.assertEqual(client.get('/static/guide.css').status_code, 200)
            self.assertEqual(client.get('/license').status_code, 200)
