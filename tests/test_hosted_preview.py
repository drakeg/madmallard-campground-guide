import unittest
from flask import Flask
from app import app

class HostedPreviewTests(unittest.TestCase):
    def test_top_level_flask_instance(self):
        self.assertIsInstance(app, Flask)
        client = app.test_client()
        for path in ('/', '/guide'):
            response = client.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(b'fictional campground', response.data)
        self.assertEqual(client.get('/health').json['persistent_storage'], False)

    def test_no_staff_access_or_mutations(self):
        client = app.test_client()
        for path in ('/setup', '/login'):
            self.assertEqual(client.get(path).status_code, 503)
            self.assertEqual(client.post(path, data={'email':'demo@example.test'}).status_code, 503)
        self.assertEqual(client.post('/guide').status_code, 405)
        self.assertEqual(client.get('/team').status_code, 404)
        self.assertIsNone(app.secret_key)
        self.assertEqual(client.get('/').headers['Cache-Control'], 'no-store')
