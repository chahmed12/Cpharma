"""
Commande manuelle de seeding pour environnement de démonstration / développement.
Usage :
    python manage.py seed_demo_data
"""

import os
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from apps.accounts.models import DoctorProfile, PharmacistProfile
from apps.payments.models import Subscription


class Command(BaseCommand):
    help = "Crée des comptes de démonstration vérifiés (usage manuel dev/démo uniquement)."

    def handle(self, *args, **options):
        User = get_user_model()
        demo_password = os.environ.get("DEMO_USER_PASSWORD", "CpharmaDemo2026!")

        med_user, created = User.objects.get_or_create(
            email="medecin.demo@cpharma.tn",
            defaults={
                "username": "medecin.demo@cpharma.tn",
                "nom": "Ben Ali",
                "prenom": "Sami",
                "role": User.Role.MEDECIN,
                "is_verified": True,
                "is_active": True,
            },
        )
        if created:
            med_user.set_password(demo_password)
            med_user.save()
            DoctorProfile.objects.get_or_create(
                user=med_user,
                defaults={
                    "specialite": "Médecine Générale",
                    "numero_ordre": "TN-MED-1001",
                    "status": DoctorProfile.Status.ONLINE,
                },
            )
            Subscription.objects.get_or_create(
                user=med_user,
                defaults={"end_date": timezone.now().date() + timedelta(days=30)},
            )

        phar_user, created = User.objects.get_or_create(
            email="pharmacien.demo@cpharma.tn",
            defaults={
                "username": "pharmacien.demo@cpharma.tn",
                "nom": "Trabelsi",
                "prenom": "Amira",
                "role": User.Role.PHARMACIEN,
                "is_verified": True,
                "is_active": True,
            },
        )
        if created:
            phar_user.set_password(demo_password)
            phar_user.save()
            PharmacistProfile.objects.get_or_create(
                user=phar_user,
                defaults={
                    "nom_pharmacie": "Officine Centrale",
                    "adresse": "Avenue Habib Bourguiba, Tunis",
                    "gouvernorat": "Tunis",
                    "numero_autorisation": "TN-PHAR-2001",
                },
            )
            Subscription.objects.get_or_create(
                user=phar_user,
                defaults={"end_date": timezone.now().date() + timedelta(days=30)},
            )

        self.stdout.write(self.style.SUCCESS("Seed de démonstration terminé."))
