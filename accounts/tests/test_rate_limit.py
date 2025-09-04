from django.test import TestCase, override_settings
from django.contrib.auth.models import User
from rest_framework.test import APIClient
from django.core.cache import cache

class PasswordChangeRateLimitTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='OldPass123!')
        self.client = APIClient()
        # Obtain token via login endpoint
        response = self.client.post('/api/accounts/auth/login/', {'username': 'tester', 'password': 'OldPass123!'}, format='json')
        self.assertEqual(response.status_code, 200)
        token = response.data['token']
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token}')
        cache.clear()

    def change_password(self, old_pw='OldPass123!', new_pw='NewPass123!'):
        return self.client.post('/api/accounts/auth/change-password/', {
            'old_password': old_pw,
            'new_password': new_pw,
            'confirm_password': new_pw,
        }, format='json')

    def test_rate_limit_enforced(self):
        # Allow first 5 attempts (even if they succeed). We'll trigger failures by reusing same old password each time with different new ones.
        for i in range(5):
            resp = self.change_password(old_pw='OldPass123!', new_pw=f'NewPassX{i}#1')
            # First attempt should succeed; subsequent will fail due to old password mismatch after first change
            self.assertIn(resp.status_code, (200, 400))
        # 6th attempt should hit rate limit
        resp6 = self.change_password(old_pw='Whatever1!', new_pw='AnotherNew123!')
        self.assertEqual(resp6.status_code, 429)

    def test_success_resets_not_required_for_limit(self):
        # Single success
        resp = self.change_password()
        self.assertEqual(resp.status_code, 200)
        # Subsequent attempts increment attempts count
        for i in range(4):
            resp2 = self.change_password(old_pw='OldPass123!', new_pw=f'XXNewPass{i}!23')
            self.assertIn(resp2.status_code, (200, 400))
        resp_limit = self.change_password(old_pw='OldPass123!', new_pw='OverflowPass!23')
        self.assertEqual(resp_limit.status_code, 429)
