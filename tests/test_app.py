import unittest

from app import create_app


class AppRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SECRET_KEY": "test-secret",
            "MONGO_URI": "",
        })
        self.client = self.app.test_client()

    def test_auth_pages_are_public(self):
        self.assertEqual(self.client.get("/login").status_code, 200)
        self.assertEqual(self.client.get("/register").status_code, 200)

    def test_dashboard_redirects_when_signed_out(self):
        response = self.client.get("/dashboard")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.headers["Location"])

    def test_finance_pages_redirect_when_signed_out(self):
        for path in ("/transactions", "/budgets", "/reports", "/categories"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertIn("/login", response.headers["Location"])

    def test_invalid_registration_does_not_need_database(self):
        response = self.client.post("/register", data={
            "name": "",
            "email": "not-an-email",
            "password": "short",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"valid na email", response.data)


if __name__ == "__main__":
    unittest.main()