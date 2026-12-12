# 03 - Stratégie de test (par exigence)

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Sources (explorées) : README (`README.md:25-118`), code/config backend (`backend/apps/*`, `backend/config/settings.py:21-184`, `backend/config/urls.py:6-13`, `backend/config/asgi.py:20-24`), frontend (`frontend/src/App.tsx:35-99`, `frontend/src/services/api.ts:1-41`, `frontend/vite.config.ts:5-10`), CI/infra (`.github/workflows/ci.yml:38-52`, `docker-compose.yml:3-90`, `frontend/nginx.conf:1-51`), inventaire/exigences/revue (`tests-plan/00-inventaire.md`, `tests-plan/01-exigences.md`, `tests-plan/02-revue.md`). Rapport/user stories numérotées : INTROUVABLE.
- Statut exigences : **reconstruites** (à valider par l'encadrant), cf. `tests-plan/01-exigences.md`.

## Légende
- **Risque** : G (gravité 1-4) x P (probabilité 1-3) = E (exposition). P1 = E>=8 ou domaine critique santé/légal ; P2 = E 4-6 ; P3 = E <=3.
- **Niveaux** : U = unitaire/composant, I = intégration, S = système/E2E, A = acceptation.
- **Type ISTQB** : F = fonctionnel, NF = non fonctionnel, ST = structurel (boîte blanche/couverture), CR = lié au changement (confirmation/régression).
- **Accès** : N = boîte noire, G = boîte grise (API/DB/rôles connus), B = boîte blanche (code/branches).
- Les niveaux/types/accès listés sont ceux **recommandés** ; un même exigence peut combiner plusieurs accès selon le niveau.

## Focus d'effort (priorité maximale)

| Domaine critique | Exigences | Justification risque | Effort attendu |
|---|---|---|---|
| Signature et vérification des ordonnances | R-009, R-010, R-011, R-021, R-022 | Ordonnance falsifiable = impact légal/santé (G4). Preuves : `backend/apps/prescriptions/views.py:29-57,95-104,206-287`, `backend/apps/prescriptions/models.py:11-38`. | P1 : cas négatifs PKI/PDF/hash, immutabilité clé, anti-rejeu, vérification acteur, expiration/dispensation (si périmètre). |
| Contrôle d'accès aux dossiers | R-003, R-004, R-012, R-013, R-014 | Fuite données médicales/KYC (G4). Preuves : `backend/apps/core/views.py:67`, `backend/apps/patients/tests.py:60-201`, `backend/apps/core/services/document_service.py:16-83`. | P1 : IDOR, RBAC, média protégé, path traversal, chiffrement au repos, upload malveillant. |
| Authentification | R-001, R-002, R-015, R-020 | Prise de session/compte (G4). Preuves : `backend/apps/core/authentication.py:41-75`, `backend/apps/accounts/services/otp_service.py:15-169`, `backend/config/settings.py:154-179`. | P1 : cookies HttpOnly, Origin/Referer, refresh rotation, OTP cooldown/lockout, login lockout, parcours inscription. |
| Disponibilité de la téléconsultation | R-005, R-006, R-007, R-008, R-019, R-023 | Rupture de soin/indisponibilité (G3) + exposition données temps réel (G4 sur confidentialité). Preuves : `backend/apps/consultations/consumers.py:6-170`, `backend/apps/consultations/views.py:20-167`, `frontend/src/hooks/useWebRTC.ts:14-30,259-263`. | P1/P2 : transitions état, auth WS, déconnexion/reconnexion, JWT expiré en session, double soumission, fallback TURN. |

## Stratégie par exigence

| ID | Exigence (reconstruite) | Risque (GxP=E) | Niveaux | Type | Accès | Priorité | Justification / preuve |
|---|---|---:|---|---|---|---|---|
| R-001 | Inscription pharmacien/médecin + OTP ; admin refusé. | G3xP2=6 | U, I, S, A | F, NF, CR | G, N | P1 | Flux critique d'entrée. OTP/cooldown/lockout testables en API (`backend/apps/accounts/urls.py:6-17`, `backend/apps/accounts/services/otp_service.py:77-169`, `backend/apps/accounts/tests.py:62-132,302-359`). S/A pour parcours complet et UX. |
| R-002 | JWT en cookies HttpOnly ; protection Origin/Referer sur mutations cookie. | G4xP2=8 | U, I, S | NF, ST, CR | B, G, N | P1 | Contrôle auth central (`backend/apps/core/authentication.py:41-75`, `backend/config/settings.py:173-179`). U/B pour branches Origin/Referer/cookie/header ; I/G pour endpoints mutatifs ; S/N pour session navigateur. |
| R-003 | Authentification + `IsVerified` sur endpoints sensibles. | G3xP2=6 | U, I, S | NF, ST, CR | B, G | P1 | Garde d'accès (`backend/apps/core/permissions.py:5-16`, `backend/apps/consultations/views.py:34`, `backend/apps/prescriptions/views.py:107`). I/G matrice rôles ; B pour permission. |
| R-004 | RBAC par rôle (PHARMACIEN/MEDECIN/ADMIN). | G3xP2=6 | I, S | F, NF, CR | G, N | P1 | Contrôle d'accès métier (`backend/apps/consultations/views.py:54-75,105-133,153-167`, `backend/apps/prescriptions/views.py:128-135`, `backend/apps/patients/views.py:42-50`). Matrice rôles/actions. |
| R-005 | Création consultation par pharmacien, médecin ONLINE requis, IDs validés. | G2xP2=4 | U, I, S | F, CR | G, N | P2 | Flux nominal consultation (`backend/apps/consultations/views.py:54-103`, `backend/apps/consultations/models.py:30-45`). I/G cas invalides ; S parcours pharmacien. |
| R-006 | Transitions d'état consultation contrôlées. | G2xP2=4 | U, I, S | F, ST, CR | B, G | P1 (disponibilité flux) | Machine d'état (`backend/apps/consultations/views.py:20-151`). B sur table de transitions ; I/G sur tous les couples état/rôle ; S sur parcours réel (inclut coupure). |
| R-007 | WebRTC/WS limité aux participants authentifiés de la consultation. | G4xP2=8 | I, S | NF, ST, CR | B, G, N | P1 | Confidentialité temps réel (`backend/apps/consultations/consumers.py:95-126`, `backend/apps/consultations/routing.py:5-9`, `backend/apps/accounts/middleware.py:40-68`). B/G sur contrôle participant ; S manuel WebRTC. |
| R-008 | Notifications temps réel ciblées (queue). | G2xP2=4 | I, S | F, CR | G, N | P2 | Groupes Channels (`backend/apps/consultations/consumers.py:6-87`, `backend/apps/prescriptions/views.py:228-235`). I avec client WS ; S bout-en-bout. |
| R-009 | Signature RSA-PSS/SHA-256, vérification serveur, PDF contrôlé. | G4xP2=8 | U, I, S | F, NF, ST, CR | B, G, N | P1 | Cœur anti-falsification (`backend/apps/prescriptions/views.py:29-104,170-240`, `backend/apps/core/services/document_service.py:25-48`). B/U sur verify_rsa_signature/hash/PDF ; I/G cas valides/invalides ; S création réelle. |
| R-010 | Pas de doublon ordonnance par consultation ; clé signature immuable. | G4xP1=4 (impact critique) | U, I | NF, ST, CR | B, G | P1 | Intégrité légale (`backend/apps/prescriptions/models.py:11-23`, `backend/apps/prescriptions/views.py:206-217`, `backend/apps/prescriptions/tests.py:190-232`). Vérifier contrainte DB + logique applicative. |
| R-011 | Vérification ordonnance restreinte aux acteurs ; clé publique immuable renvoyée. | G3xP2=6 | I, S | F, NF, CR | G, N | P1 | Endpoint sensible (`backend/apps/prescriptions/views.py:242-287`). I/G matrice anonyme/non-vérifié/tiers/acteur/admin ; S vérification côté UI. |
| R-012 | Médias/dossiers servis via endpoint protégé + X-Accel-Redirect, anti-traversal. | G4xP2=8 | U, I, S | NF, ST, CR | B, G, N | P1 | Accès données médicales/KYC (`backend/apps/core/views.py:67`, `backend/config/urls.py:13`, `frontend/nginx.conf:23-36`, `backend/apps/core/tests.py:134-200`). B sur résolution chemin ; I/G matrice accès. |
| R-013 | Chiffrement au repos des données médicales (Fernet). | G4xP1=4 (impact critique) | I | NF, CR | G, B | P1 | Confidentialité repos (`backend/config/settings.py:21-29`, `backend/apps/patients/tests.py:158-201`). Vérification SQL brut + lecture ORM. |
| R-014 | Validation upload KYC (taille, type réel, UUID). | G3xP2=6 | U, I | NF, ST, CR | B, G | P1 | Surface upload (`backend/apps/core/services/document_service.py:16-83`, `backend/apps/accounts/tests.py:534-579`). B sur détection MIME/signatures ; I via endpoints upload. |
| R-015 | Anti-abus OTP/login (cooldown, lockout, throttling). | G3xP2=6 | U, I | NF, ST, CR | B, G | P1 | Disponibilité/auth (`backend/apps/accounts/services/otp_service.py:15-21,77-169`, `backend/apps/accounts/views.py:78-106,166-206,441-494`). U/B fenêtres/compteurs ; I/G scénarios 429/401. |
| R-016 | Audit des actions sensibles avec IP. | G3xP2=6 | U, I | NF, CR | G, B | P2 | Traçabilité (`backend/apps/core/models.py:10-105`, `backend/apps/core/tests.py:201-221`). I vérifier création entrée après actions clés ; définir matrice (A-013). |
| R-017 | Paiements/abonnements cohérents. | G3xP2=6 | I, S, A | F, NF, CR | G, N | P2 | Risque financier ; atomicité bout-en-bout non prouvée (`README.md:55-56`, `backend/apps/payments/urls.py:11-26`, `backend/apps/payments/views.py:22,80-82`). A nécessaire pour règle métier. |
| R-018 | Durcissement infra (Docker/Nginx/healthchecks/headers). | G2xP2=4 | S | NF, CR | N, G | P3 | Sanity infra (`docker-compose.yml:4-90`, `frontend/nginx.conf:5-12`). Vérifier headers/healthchecks ; "production-ready" reste non mesurable (A-001). |
| R-019 | Signalisation vidéo résiliente + transport WebRTC sécurisé. | G3xP2=6 | S, I | NF, CR | N, G | P1 (disponibilité) | Continuité service (`frontend/src/hooks/useWebRTC.ts:14-30,259-263`, `docker-compose.yml:30-42`, README `README.md:32,117`). DTLS/SRTP = propriété navigateur (limite) ; tester reconnexion/backoff/TURN en S. |
| R-020 | Consentements légaux tracés (version/IP). | G3xP1=3 | I, A | NF, F, CR | G, N | P2 | Preuve juridique (`backend/apps/accounts/models.py:42-63`, `backend/apps/accounts/serializers.py:173-197`, `frontend/src/pages/auth/DoctorRegister.tsx:200-202`). A pour conformité attendue. |
| R-021 | Expiration ordonnance (implicite). | G3xP2=6 | I, S, A | F, NF | G, N | P1 (si exigence confirmée) | **INTROUVABLE dans code** (`backend/apps/prescriptions/models.py:4-38` sans champ expiration). À valider avant conception de tests de confirmation. |
| R-022 | Anti-sur-délivrance / dispensation maîtrisée (implicite). | G3xP2=6 | I, S, A | F, NF, CR | G, N | P1 (si exigence confirmée) | Champ `is_dispensed` existe (`backend/apps/prescriptions/models.py:34`) ; endpoint/action dispense INTROUVABLE (`backend/apps/prescriptions/views.py`, recherche `dispense` sans résultat). |
| R-023 | Idempotence double soumission/signature (implicite). | G3xP2=6 | I, S | F, NF, ST | G, B | P1 | Doublon consultation bloqué (`backend/apps/prescriptions/views.py:206-210`) mais retry/idempotency key INTROUVABLE. Tester double clic/retry/race. |

## Niveaux - détail d'exécution

| Niveau | But | Cas prioritaires | Environnement / preuve |
|---|---|---|---|
| Unitaire (U) | Branches/logique pure | `verify_rsa_signature` (signature valide/invalide/malformée), `detect_mime_from_bytes`, validation PDF/hash, transitions consultation, OTP cooldown/attempts, extraction/origine cookie. | `backend/apps/prescriptions/views.py:29-104`, `backend/apps/core/services/document_service.py:25-83`, `backend/apps/consultations/views.py:20-29`, `backend/apps/accounts/services/otp_service.py:77-169`, `backend/apps/core/authentication.py:10-38`. |
| Intégration (I) | API + DB + permissions + serializers + audit | Matrices RBAC/IDOR, login/refresh/logout, OTP/reset, upload KYC, création/vérification ordonnance, média protégé, WS auth. | Django DRF APITestCase/Channels tests ; existants 46 OK (`tests-plan/00-inventaire.md`). |
| Système (S) | Parcours bout-en-bout sur stack réelle | Pharmacien->consultation->WS/vidéo->signature->vérification->dispense ; coupure réseau ; expiration JWT ; navigateur WebCrypto. | Docker Compose (`docker-compose.yml:3-90`), Nginx (`frontend/nginx.conf:1-51`), TURN (`docker-compose.yml:30-42`). |
| Acceptation (A) | Validation métier/légale | Validité ordonnance, preuve de signature, traçabilité consentement, règles paiement/dispensation. | Démo encadrant ; critères à formaliser (questions Q1-Q12 de `tests-plan/02-revue.md`). |

## Ordre d'exécution recommandé

1. **P1 Sécurité/PKI/accès** : R-002, R-009, R-010, R-011, R-012, R-013, R-001, R-003, R-004, R-014, R-015.
2. **P1 Disponibilité téléconsultation** : R-006, R-007, R-019, R-023 (scénarios coupure/reconnexion/JWT expiré).
3. **P2 Fonctionnel métier** : R-005, R-008, R-016, R-017, R-020, R-022.
4. **P3 Sanité infra/doc** : R-018, anomalies A-001/A-002/A-003.

## Critères d'entrée / sortie (rappel)

- Entrée : environnement exécutable (`config.test_settings`, `.github/workflows/ci.yml:38-52`) ; exigences reconstruites revues.
- Sortie : 100% P1 exécutés, 0 défaut Critique/Élevé ouvert sur signature/accès/auth/téléconsultation ; preuves d'exécution consignées ; anomalies restantes tracées.

## Limites / hypothèses

- H-01 : exigences reconstruites, non validées par l'encadrant.
- H-02 : DTLS/SRTP non testable par Django ; vérification via comportement navigateur/outillage externe.
- H-03 : SQLite test != PostgreSQL prod (`backend/config/test_settings.py:16-23`, `docker-compose.yml:4-18`).
- H-04 : pas d'environnement TURN réel validé ici ; config présente (`docker-compose.yml:30-42`).
- H-05 : R-021/R-022/R-023 sont des exigences implicites (INTROUVABLE ou partiel) ; stratégie conditionnelle.
