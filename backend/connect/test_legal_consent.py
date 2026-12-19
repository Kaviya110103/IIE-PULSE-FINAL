from django.test import TestCase
from unittest.mock import patch
from rest_framework.test import APIClient
from .models import PublicUser


class RegistrationConsentTests(TestCase):
    @patch('connect.api_views.send_email_async')
    def test_mobile_registration_without_branch_or_source_emails_credentials(self, send_email):
        response = APIClient().post('/api/public-users/register/', {
            'name': 'New Learner', 'email': 'learner@example.com',
            'mobile': '9876543210', 'qualification': 'Graduate',
            'location': 'Coimbatore',
            'legal_accepted': True, 'legal_version': '2026-11-27',
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        user = PublicUser.objects.get(email='learner@example.com')
        self.assertEqual(user.branch, '')
        self.assertEqual(user.source, '')
        self.assertEqual(user.area_of_interest, '')
        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.kwargs['recipient_list'], ['learner@example.com'])
        login = APIClient().post('/api/public-users/login/', {
            'username': 'learner@example.com', 'password': '9876543210',
        }, format='json')
        self.assertEqual(login.status_code, 200, login.data)
        self.assertTrue(login.data['data']['public_session'])

    def test_registration_requires_current_explicit_consent(self):
        client = APIClient()
        data = {
            'name': 'Consent Test', 'email': 'consent@example.com',
            'mobile': '9876543210', 'branch': '100ft', 'source': 'google',
        }
        for extra in [{}, {'legal_accepted': False}, {'legal_accepted': True, 'legal_version': 'old'}]:
            response = client.post('/api/public-users/register/', {**data, **extra}, format='json')
            self.assertEqual(response.status_code, 400)
        self.assertFalse(PublicUser.objects.filter(email=data['email']).exists())
        response = client.post('/api/public-users/register/', {
            **data, 'legal_accepted': True, 'legal_version': '2026-11-27',
        }, format='json')
        self.assertIn(response.status_code, [200, 201], response.data)
        user = PublicUser.objects.get(email=data['email'])
        self.assertIsNotNone(user.legal_accepted_at)
        self.assertEqual(user.legal_version, '2026-11-27')
