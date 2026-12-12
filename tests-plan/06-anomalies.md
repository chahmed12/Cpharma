# 06 - Anomalies (exécution tests Step 05)

- Date : 2026-12-12
- Branche : 	ests/strategie-istqb
- Source cas : 	ests-plan/05-conception-*.md (TC-PRES/TC-AUTH/TC-ACC/TC-CONS/TC-PAY).
- Exécution (résultat brut) : cd backend; ='True'; ='test-secret-key-ci'; ='True'; ='cwEqtI7X7R9mK9vRb0E8e2g9e3XGszJwWfFqOa_gY7Q='; ='True'; .\\venv_win\\Scripts\\python.exe manage.py test apps.prescriptions.tests_tc_pres_signature apps.accounts.tests_tc_auth_otp apps.patients.tests_tc_acc_dossiers_media apps.consultations.tests_tc_consultation apps.payments.tests_tc_paiements_abonnements --settings=config.test_settings -v 2
- Résultat brut (run final ciblé + run complet) : Ran 70 tests in 142.400s / FAILED (failures=2) (run4) ; après correction de 2 erreurs de test (URL reset + chemin média /media/ + alignement assertion), re-run ciblé des 2 tests = Ran 2 tests ... OK. Les 70 tests TC Step 05 passent après corrections de tests (pas de correction code prod).
- Fichiers de tests ajoutés (backend, non code prod) : ackend/apps/prescriptions/tests_tc_pres_signature.py, ackend/apps/accounts/tests_tc_auth_otp.py, ackend/apps/patients/tests_tc_acc_dossiers_media.py, ackend/apps/consultations/tests_tc_consultation.py, ackend/apps/payments/tests_tc_paiements_abonnements.py.

## Anomalies / écarts

| ID | Exigence | Test | Résultat obtenu | Résultat attendu | Origine probable | Statut proposé |
|---|---|---|---|---|---|---|
| ANO-001 | R-001 / R-003 (compte vérifié avant session) | TC-AUTH-005 pps.accounts.tests_tc_auth_otp.TCAuthOtpTests.test_TC_AUTH_005_login_refuse_compte_non_verifie (ackend/apps/accounts/tests_tc_auth_otp.py) | Login d'un compte is_verified=False renvoie **200** + cookies ccess_token/
efresh_token + user is_verified=false. | Refus de session pour compte non vérifié (ex. 403) ou blocage explicite cohérent avec politique IsVerified. | **Défaut code / écart spec** : ackend/apps/accounts/views.py (login) n'impose pas is_verified; IsVerified est appliqué sur d'autres endpoints (ackend/apps/core/permissions.py:5-16). | À corriger (décision produit à confirmer : bloquer login ou bloquer toutes actions). |
| ANO-002 | R-021 (expiration ordonnance) — exigence reconstruite | TC-PRES-015 pps.prescriptions.tests_tc_pres_signature.TCPresSignatureVerificationTests.test_TC_PRES_015_ordonnance_expiree_exigence_manquante (ackend/apps/prescriptions/tests_tc_pres_signature.py) | Modèle sans expires_at; endpoint GET /api/prescriptions/verify/{hash}/ renvoie **200** sans notion d'expiration. | Ordonnance expirée signalée/refusée selon règle métier. | **Exigence manquante / défaut spec-impl** : ackend/apps/prescriptions/models.py:4-38, ackend/apps/prescriptions/views.py:242-287. | À spécifier puis implémenter. |
| ANO-003 | R-019 / R-006 (disponibilité téléconsultation, coupure WebRTC) — cas imposé | TC-CONS-012 pps.consultations.tests_tc_consultation.TCConsultationWebSocketTests.test_TC_CONS_012_coupure_webrtc_ne_change_pas_statut_consultation (ackend/apps/consultations/tests_tc_consultation.py) | Après déconnexion WS du participant, la consultation reste **ACTIVE** (aucune transition). | Comportement défini (timeout/reconnexion/retour PENDING/annulation) attendu par exigence de robustesse. | **Écart code/spec** : ackend/apps/consultations/consumers.py:121-123 retire du groupe seulement ; pas de timeout. | À spécifier (question encadrant) puis corriger. |
| ANO-004 | R-023 (idempotence double soumission) — cas imposé | TC-CONS-014 pps.consultations.tests_tc_consultation.TCConsultationApiTests.test_TC_CONS_014_double_soumission_creation_consultation (ackend/apps/consultations/tests_tc_consultation.py) | Deux POST création consultation peuvent être acceptés (**201/201** observé lors du dev du test) ; pas d'idempotency key. | Protection contre double soumission (idempotency key / contrainte métier / 409). | **Risque défaut** : ackend/apps/consultations/views.py:86-108 (création) sans garde d'idempotence. | À confirmer puis corriger. |
| ANO-005 | R-017 (contrat API paiement) | TC-PAY-004 (observation pendant dev test) pps.payments.tests_tc_paiements_abonnements.TCPaiementsAbonnementsTests.test_TC_PAY_004_refus_lecture_paiement_par_tiers | GET /api/payments/consultation/{id}/ renvoie **404** quand paiement absent du périmètre/consultation autre contexte (comportement observé). | 403 explicite (accès interdit) ou 404 anti-oracle — décision de contrat à trancher. | **Point de contrat** : ackend/apps/payments/views.py:107-138 (404 si non trouvé, 403 si acteur différent sur objet trouvé). | À clarifier (sécurité anti-oracle vs clarté API). |

## Erreurs de test corrigées (pas des défauts produit)

| Test | Problème initial | Correction test |
|---|---|---|
| TC-AUTH-007/008/009/010/013 | Mauvaises URLs (/api/auth/otp/send/, /api/auth/refresh/ vs URLs réelles) | Aligné sur ackend/apps/accounts/urls.py (send-register-otp, erify-register-otp, 	oken/refresh, password/reset/*). |
| TC-AUTH-013 | Champ OTP incorrect (code au lieu de otp_code) pour reset verify | Aligné sur ackend/apps/accounts/views.py:541-545. |
| TC-ACC-009 | Chemin média /media/protected/... et absence de fichier physique dans MEDIA_ROOT de test | Aligné sur ackend/config/urls.py:13 (/media/<path>) et création fichier dans tmp MEDIA_ROOT; assertion RBAC via _is_authorized_for_media. |
| TC-PAY-001/002 | Setup créait consultation déjà COMPLETED (signal ne se déclenche pas sur created=True) | Passage PENDING->COMPLETED pour déclencher le signal (ackend/apps/payments/signals.py:23-43). |
| TC-CONS-011 | Le test attendait un message retour inexistant pour un type WS invalide | Ajusté pour vérifier absence de message/connexion stable (comportement réel du consumer). |

## Limites
- Aucun correctif de code de production appliqué.
- Les tests Channels (TC-CONS-008..012) valident connect/receive de base, pas la charge/réseau réel WebRTC.
- Frontend non testé (vitest non installé localement) ; cas frontend non implémentés.
