from django.test import TestCase
from rest_framework.test import APIClient
from .models import PublicUser


class RegistrationConsentTests(TestCase):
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
