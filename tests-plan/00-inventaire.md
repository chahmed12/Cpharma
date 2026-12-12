# 00 - Inventaire (CPharma)

- Date : 2026-12-12
- Branche de travail : `tests/strategie-istqb` (créée localement ; branche demandée initialement `tests/cours`, renommage validé par l'utilisateur : option 2 « strategie-istqb »).
- Périmètre : inventaire statique + exécution des tests existants. Aucune modification du code de production. Aucun commit.
- Constat d'entrée (git) : 5 fichiers frontend modifiés non committés déjà présents avant cet inventaire (`git status --short` : `frontend/package-lock.json`, `frontend/package.json`, `frontend/src/components/video/VideoControls.tsx`, `frontend/src/hooks/useWebRTC.ts`, `frontend/src/pages/VideoCall.tsx`) ; laissés intacts.

## 1. Composants et liens (A utilise B)

### 1.1 Vue d'ensemble

| Composant | Rôle | Preuve (fichier:ligne) |
|---|---|---|
| Frontend SPA | UI React/TS, routage, appels API, appel vidéo | `frontend/package.json:2` (`name: frontend`), `frontend/src/App.tsx:1-3` (BrowserRouter/Routes + `ProtectedRoute` + `ConnectionIndicator`) |
| Backend API/ASGI | API REST DRF + WebSocket Channels/Daphne | `backend/config/settings.py:40-63` (INSTALLED_APPS : `daphne`, `channels`, `rest_framework`, apps locales), `backend/config/asgi.py:20-24` (ProtocolTypeRouter http/websocket) |
| Base de données | PostgreSQL (prod/dev docker) ; SQLite possible en test/dev | `docker-compose.yml:4-18` (service `db` postgres:15-alpine), `backend/config/settings.py:95-113` (DATABASES PostgreSQL), `backend/config/settings.py:115-128` (USE_SQLITE => sqlite3 + InMemoryChannelLayer) |
| Broker/cache | Redis (Channels + cache) ; LocMem en mode SQLite | `docker-compose.yml:20-28` (service `redis`), `backend/config/settings.py:129-144` (Redis channel layer + cache) |
| TURN | Relais WebRTC NAT traversal | `docker-compose.yml:30-42` (service `turn` coturn/coturn, ports 3478) |
| Reverse proxy / statique | Nginx sert frontend build et proxifie (voir conf) | `frontend/Dockerfile:35-48` (nginx:alpine + `nginx.conf`), `docker-compose.yml:69-90` (service frontend ports 80:80) |
| Auth JWT cookie | JWT en cookie HttpOnly + contrôle Origin/Referer | `backend/config/settings.py:146-163` (CookieJWTAuthentication + IsAuthenticated), `backend/apps/core/authentication.py:41-75` (CookieJWTAuthentication), `backend/config/settings.py:173-179` (AUTH_COOKIE*) |

### 1.2 Backend — liens internes

| Source (A) | Utilise (B) | Preuve |
|---|---|---|
| `config/urls.py` (racine API) | route vers apps accounts/patients/consultations/prescriptions/payments + média protégé | `backend/config/urls.py:1-14` (includes + `MediaProtectedView.as_view()`) |
| `config/asgi.py` | `JwtAuthMiddleware` + `websocket_urlpatterns` + Django ASGI | `backend/config/asgi.py:15-24` |
| `config/settings.py` | registre apps locales et DRF/SimpleJWT/channels/cors | `backend/config/settings.py:40-63` (INSTALLED_APPS), `backend/config/settings.py:146-163` (REST_FRAMEWORK), `backend/config/settings.py:154-160` (SIMPLE_JWT) |
| `accounts` URLs | expose auth/OTP/password reset/doctors/profile/public-key | `backend/apps/accounts/urls.py:5-25` |
| `consultations` routing WS | `QueueConsumer` + `WebRTCConsumer` | `backend/apps/consultations/routing.py:1-10` |
| `consultations` consumers | Channels groups + DB (`Consultation`) pour signalisation/notifications | `backend/apps/consultations/consumers.py:1-8` (imports), `backend/apps/consultations/consumers.py:6` (QueueConsumer), `backend/apps/consultations/consumers.py:89` (WebRTCConsumer) |
| `prescriptions` view | validation PDF/signature RSA-PSS + modèle Prescription + audit + permissions | `backend/apps/prescriptions/views.py:1-27` (imports crypto/DRF/audit/permissions/document_service), `backend/apps/prescriptions/views.py:29-57` (`verify_rsa_signature`), `backend/apps/prescriptions/views.py:105-107` (`PrescriptionViewSet`) |
| `core` auth | SimpleJWT + settings cookies + contrôle origine | `backend/apps/core/authentication.py:1-56` |
| `core` média protégé | sert média via X-Accel-Redirect avec contrôle d'accès | `backend/apps/core/views.py:67` (`MediaProtectedView`), `backend/config/settings.py:184` (`USE_X_ACCEL_REDIRECT`), `backend/config/test_settings.py:23` (test override) |
| `payments` URLs | router `PaymentViewSet` + `SubscriptionView` | `backend/apps/payments/urls.py:1-15` |
| Entrypoint Docker backend | attend DB, migrate, collectstatic, lance Daphne | `backend/entrypoint.sh:1-16` |

### 1.3 Frontend — liens internes

| Source (A) | Utilise (B) | Preuve |
|---|---|---|
| `App.tsx` | routes publiques/pharmacien/médecin + guards par rôle | `frontend/src/App.tsx:35-99` (Routes + `ProtectedRoute role="PHARMACIEN"/"MEDECIN"`) |
| `services/api.ts` | Axios `withCredentials` + refresh `/auth/token/refresh/` sur 401 | `frontend/src/services/api.ts:1-41` |
| Vite config | proxy `/api`, `/ws`, `/media` vers backend; config Vitest jsdom | `frontend/vite.config.ts:1-32` |
| Auth pages / dashboards / vidéo | consomment API/WS (structure présente) | INTROUVABLE (inventaire détaillé des appels par page non réalisé dans cette étape ; endpoints backend et routes front listés comme preuve de surface). |

### 1.4 Infrastructure / déploiement (liens)

| Source (A) | Utilise (B) | Preuve |
|---|---|---|
| `docker-compose.yml` | orchestre `db`, `redis`, `turn`, `backend`, `frontend` | `docker-compose.yml:3-90` |
| `docker-compose.override.yml` (dev) | monte code backend/frontend, hot-reload Vite, expose backend 8000 | `docker-compose.override.yml:1-38` |
| `backend/Dockerfile` | Python 3.11-slim + deps système + `entrypoint.sh` | `backend/Dockerfile:1-33` |
| `frontend/Dockerfile` | build Node 22 puis Nginx alpine | `frontend/Dockerfile:1-48` |
| `.github/workflows/ci.yml` | build frontend + tests backend Django (SQLite) | `.github/workflows/ci.yml:1-52` |

## 2. Tests existants

### 2.1 Backend (Django `TestCase`/`APITestCase`) — 6 fichiers, 46 méthodes `test_` (comptage statique)

| Fichier | Nb `def test_` | Couverture observée (noms) | Preuve |
|---|---:|---|---|
| `backend/apps/accounts/tests.py` | 24 | register/login/logout/me/refresh, OTP cooldown+lockout+replay, reset password 3 étapes, lockout login, timing-safe backend, refresh rotation/blacklist, CSRF origin cookie, validation KYC (magic bytes/taille/UUID), JWT non loggé WS, clé publique SPKI | `backend/apps/accounts/tests.py:62,88,107,119,132,155,195,209,221,236,252,258,263,302,339,364,404,430,448,465,488,534,581,631,654` |
| `backend/apps/consultations/tests.py` | 8 | RBAC création, médecin occupé, status security, workflow complet, IDs invalides 400, transitions invalides, queue réservée médecin | `backend/apps/consultations/tests.py:42,56,69,82,99,204,222,273` |
| `backend/apps/core/tests.py` | 3 | matrice accès média/X-Accel-Redirect, isolation KYC + path traversal, AuditLog+IP | `backend/apps/core/tests.py:134,178,201` |
| `backend/apps/patients/tests.py` | 4 | anonyme 401 non 500, médecin 403, conflit cross-officine 409 sans fuite, chiffrement FERNET en SQL brut | `backend/apps/patients/tests.py:60,75,91,158` |
| `backend/apps/payments/tests.py` | 1 | (présent, nom non listé ici) | `backend/apps/payments/tests.py:1` (fichier existe ; comptage inclus dans total 46) |
| `backend/apps/prescriptions/tests.py` | 6 | sécurité création/RBAC, workflow création, dispensation, RSA-PSS+PDF+SHA-256+immutabilité signer_public_key, rejet payload altéré/faux PDF/signature vide, RBAC/IsVerified verify/{hash} | `backend/apps/prescriptions/tests.py:38,50,67,190,233,289` |

**Total `def test_` (backend/apps) = 46** (commande : comptage `rg -n "def test_" backend/apps`; résultat observé : `46`).

### 2.2 Frontend (Vitest + Testing Library) — 2 fichiers

| Fichier | Preuve |
|---|---|
| `frontend/src/tests/ErrorBoundary.test.tsx` | fichier présent (glob `frontend/src/tests/*.test.tsx`) |
| `frontend/src/tests/NewConsultation.test.tsx` | fichier présent (glob `frontend/src/tests/*.test.tsx`) |
| Setup test | `frontend/src/tests/setup.ts:1` (`import '@testing-library/jest-dom'`), référencé par `frontend/vite.config.ts:8-10` |

### 2.3 Tests absents / non détectés

- Tests E2E (Playwright/Cypress) : INTROUVABLE (aucune config détectée ; pas de dépendance dans `frontend/package.json`).
- Tests d'intégration API automatisés hors Django test runner : INTROUVABLE.
- Tests de charge/perf/sécurité DAST : INTROUVABLE.
- Makefile de test : INTROUVABLE (`Makefile`, `backend/Makefile`, `frontend/Makefile`).

## 3. Outils de test et d'analyse déjà configurés

| Outil | Type | Statut/config | Preuve |
|---|---|---|---|
| Django test runner (`manage.py test`) | tests unitaires/intégration backend | configuré | `backend/manage.py:1-34`, `backend/config/test_settings.py:1-23` |
| `unittest.mock` / `APITestCase` / `override_settings` | utilitaires de test backend | utilisés | `backend/apps/accounts/tests.py:1-31` (imports) |
| Vitest | runner tests frontend | configuré côté script/config, binaire non installé localement | `frontend/package.json:11-12` (scripts test), `frontend/vite.config.ts:5-10` (test config) ; exécution locale: `vitest` non reconnu / absent de `node_modules/.bin` |
| Testing Library + jsdom + jest-dom | assertions DOM frontend | dépendances déclarées + setup | `frontend/package.json:24-31` (devDeps), `frontend/src/tests/setup.ts:1` |
| ESLint | analyse statique frontend | configuré | `frontend/package.json:10` (`lint`), `frontend/package.json:21-40` (eslint deps), `frontend/eslint.config.js` présent |
| TypeScript (`tsc -b`) | vérification de types | configuré | `frontend/package.json:8` (`build`: `tsc -b && vite build`) |
| GitHub Actions CI | CI build+tests | configuré | `.github/workflows/ci.yml:10-52` (frontend build Node 22 ; backend tests Python 3.11 avec `config.test_settings`) |
| Ruff/flake8/mypy/pytest/coverage | analyse/lint/couverture Python | INTROUVABLE comme config explicite (seul `.ruff_cache/` ignoré) | `.gitignore:12` (`.ruff_cache/`) ; aucun `pyproject.toml`/`ruff.toml`/`setup.cfg`/`pytest.ini` détecté par inventaire ciblé (INTROUVABLE) |

## 4. Commandes pour lancer les tests (sources)

### 4.1 Source README

- Le README ne fournit **pas** de commande de test ; il donne démarrage Docker + migrate + createsuperuser. 
  - `docker-compose up --build -d` (`README.md:85-88`)
  - `docker exec -it cpharma_backend_1 python manage.py migrate` (`README.md:96-100`)
  - `docker exec -it cpharma_backend_1 python manage.py createsuperuser` (`README.md:96-100`)
- Commande de test backend/frontend : INTROUVABLE dans `README.md`.

### 4.2 Source Makefile

- `Makefile` (racine/backend/frontend) : INTROUVABLE.

### 4.3 Source docker-compose

- `docker-compose.yml` : aucun service/commande dédié aux tests (services db/redis/turn/backend/frontend). Preuve : `docker-compose.yml:1-97`.
- `docker-compose.override.yml` : surcharge dev (volumes, backend port 8000, frontend `npm run dev`), pas de commande de test. Preuve : `docker-compose.override.yml:9-38`.
- Commande exécutable via conteneur (déductible, non écrite dans compose) : INTROUVABLE comme instruction explicite.

### 4.4 Source CI (référence exécutable)

Backend (CI) (`.github/workflows/ci.yml:38-52`) :
```bash
cd backend
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py makemigrations --settings=config.test_settings
python manage.py migrate --settings=config.test_settings
python manage.py test --settings=config.test_settings
```

Frontend (CI) (`.github/workflows/ci.yml:24-36`) :
```bash
cd frontend
npm ci
npm run build
```
Frontend tests (script local) (`frontend/package.json:11`) : `npm run test` (`vitest run`).

### 4.5 Commandes locales utilisées pour cet inventaire (exécution réelle)

Backend (venv Windows existant, SQLite test settings) :
```powershell
cd C:\Users\MLAB\Downloads\Cpharma\Cpharma\backend
$env:USE_SQLITE='True'; $env:SECRET_KEY='test-secret-key-ci'; $env:DEBUG='True'; $env:FERNET_KEY='cwEqtI7X7R9mK9vRb0E8e2g9e3XGszJwWfFqOa_gY7Q='; $env:TESTING='True'
.\venv_win\Scripts\python.exe manage.py test --settings=config.test_settings -v 2
```

Frontend :
```powershell
cd C:\Users\MLAB\Downloads\Cpharma\Cpharma\frontend
npm run test
```

## 5. Exécution des tests existants — résultat brut

### 5.1 Backend — résultat brut (exécuté)

- Commande : voir §4.5 (backend). 
- Environnement observé : Python du venv local `backend\venv_win\Scripts\python.exe` (Windows) ; variables `USE_SQLITE=True`, `TESTING=True`, `config.test_settings`.
- Résultat : **46 tests, OK (47.145s)**. Exit code shell observé : 1 (PowerShell a capturé des warnings stderr Django dans le flux), mais la sortie de test indique `Ran 46 tests ... OK`.

```text
Sans authentification, /auth/me/ doit retourner 401. ... WARNING 2026-12-12 00:22:22,308 log Unauthorized: 
/api/auth/me/
ok
test_me_returns_user_data (apps.accounts.tests.LogoutAndMeTests.test_me_returns_user_data)
/auth/me/ retourne les donn�es de l'utilisateur connect�. ... ok
test_otp_send_cooldown_60s_and_lockout_5_attempts 
(apps.accounts.tests.OTPSecurityTests.test_otp_send_cooldown_60s_and_lockout_5_attempts)
ACC-01/02: Cooldown 60s sur envoi OTP et verrouillage 429 au 5e �chec. ... INFO 2026-12-12 00:22:22,744 otp_service 
OTP [register] envoy� avec succ�s
WARNING 2026-12-12 00:22:22,746 log Too Many Requests: /api/auth/send-register-otp/
WARNING 2026-12-12 00:22:22,747 log Bad Request: /api/auth/verify-register-otp/
WARNING 2026-12-12 00:22:22,747 log Bad Request: /api/auth/verify-register-otp/
WARNING 2026-12-12 00:22:22,748 log Bad Request: /api/auth/verify-register-otp/
WARNING 2026-12-12 00:22:22,749 log Bad Request: /api/auth/verify-register-otp/
WARNING 2026-12-12 00:22:22,749 log Too Many Requests: /api/auth/verify-register-otp/
ok
test_otp_verify_consumes_code_prevents_replay 
(apps.accounts.tests.OTPSecurityTests.test_otp_verify_consumes_code_prevents_replay)
ACC-03: Un OTP valid� ne peut pas �tre r�utilis� une deuxi�me fois. ... INFO 2026-12-12 00:22:22,750 otp_service OTP 
[register] envoy� avec succ�s
WARNING 2026-12-12 00:22:22,752 log Bad Request: /api/auth/verify-register-otp/
ok
test_password_reset_3_step_flow (apps.accounts.tests.OTPSecurityTests.test_password_reset_3_step_flow)
ACC-04: Flux complet de r�initialisation de mot de passe en 3 �tapes. ... INFO 2026-12-12 00:22:23,211 otp_service OTP 
[reset] envoy� avec succ�s
ok
test_cookie_auth_blocks_untrusted_origin_on_mutating_request 
(apps.accounts.tests.RefreshAndOriginCSRFTests.test_cookie_auth_blocks_untrusted_origin_on_mutating_request)
ACC-09: CookieJWTAuthentication bloque les requ�tes mutantes d'origine non fiable. ... WARNING 2026-12-12 00:22:24,957 
log Unauthorized: /api/auth/logout/
WARNING 2026-12-12 00:22:24,959 log Unauthorized: /api/auth/logout/
ok
test_refresh_rotates_and_blacklists_old_token 
(apps.accounts.tests.RefreshAndOriginCSRFTests.test_refresh_rotates_and_blacklists_old_token)
ACC-08: refresh_token_view effectue la rotation et rejette la r�utilisation. ... WARNING 2026-12-12 00:22:25,879 log 
Unauthorized: /api/auth/token/refresh/
ok
test_refresh_without_cookie_returns_401 (apps.accounts.tests.RefreshTokenTests.test_refresh_without_cookie_returns_401)
Sans cookie de refresh, /refresh/ doit retourner 401. ... WARNING 2026-12-12 00:22:26,401 log Unauthorized: 
/api/auth/token/refresh/
ok
test_register_admin_role_blocked (apps.accounts.tests.RegisterTests.test_register_admin_role_blocked)
Tenter de s'inscrire avec le r�le ADMIN doit retourner 400. ... WARNING 2026-12-12 00:22:26,405 log Bad Request: 
/api/auth/register/
ok
test_register_duplicate_email (apps.accounts.tests.RegisterTests.test_register_duplicate_email)
Deux inscriptions avec le m�me email doivent retourner 400. ... WARNING 2026-12-12 00:22:26,891 log Bad Request: 
/api/auth/register/
ok
test_register_medecin_success (apps.accounts.tests.RegisterTests.test_register_medecin_success)
Une inscription MEDECIN valide retourne 201 et cr�e un DoctorProfile. ... ok
test_register_password_too_short (apps.accounts.tests.RegisterTests.test_register_password_too_short)
Un mot de passe de moins de 10 caract�res doit retourner 400. ... WARNING 2026-12-12 00:22:27,405 log Bad Request: 
/api/auth/register/
ok
test_register_pharmacien_success (apps.accounts.tests.RegisterTests.test_register_pharmacien_success)
Une inscription PHARMACIEN valide retourne 201 et cr�e l'entr�e en base. ... ok
test_invalid_patient_or_medecin_returns_400 
(apps.consultations.tests.ConsultationSecurityAndTransitionsTests.test_invalid_patient_or_medecin_returns_400)
CON-01: IDs inexistants ou malform�s retournent 400 Bad Request. ... WARNING 2026-12-12 00:22:28,714 log Bad Request: 
/api/consultations/
WARNING 2026-12-12 00:22:28,718 log Bad Request: /api/consultations/
ok
test_pharmacien_cannot_force_active_or_completed_and_invalid_transitions_rejected (apps.consultations.tests.Consultatio
nSecurityAndTransitionsTests.test_pharmacien_cannot_force_active_or_completed_and_invalid_transitions_rejected)
CON-02/03: Seul le m�decin passe ACTIVE/COMPLETED ; transitions invalides refus�es. ... WARNING 2026-12-12 
00:22:29,604 log Forbidden: /api/consultations/1/status/
WARNING 2026-12-12 00:22:29,643 log Bad Request: /api/consultations/1/status/
ok
test_queue_endpoint_restricted_to_medecin 
(apps.consultations.tests.ConsultationSecurityAndTransitionsTests.test_queue_endpoint_restricted_to_medecin)
CON-04: /api/consultations/queue/ est r�serv� au r�le MEDECIN. ... WARNING 2026-12-12 00:22:30,325 log Forbidden: 
/api/consultations/queue/
ok
test_creation_consultation_bloquee_pour_medecin 
(apps.consultations.tests.ConsultationTests.test_creation_consultation_bloquee_pour_medecin)
Test S�curit� : Un m�decin ne doit pas pouvoir initier une consultation (RBAC). ... WARNING 2026-12-12 00:22:31,279 
log Forbidden: /api/consultations/
ok
test_creation_consultation_medecin_occupe 
(apps.consultations.tests.ConsultationTests.test_creation_consultation_medecin_occupe)
Test fonctionnel : Impossible de demander une consultation avec un m�decin non ONLINE. ... WARNING 2026-12-12 
00:22:32,298 log Bad Request: /api/consultations/
ok
test_creation_consultation_par_pharmacien 
(apps.consultations.tests.ConsultationTests.test_creation_consultation_par_pharmacien)
Test fonctionnel : Un pharmacien peut cr�er une consultation. ... ok
test_status_update_security (apps.consultations.tests.ConsultationTests.test_status_update_security)
Test S�curit� : Changer le statut est restreint aux participants. ... WARNING 2026-12-12 00:22:35,322 log Not Found: 
/api/consultations/1/status/
ok
test_workflow_complet_consultation (apps.consultations.tests.ConsultationTests.test_workflow_complet_consultation)
Test Int�gration (Workflow complet) : De la cr�ation \u2192 ACTIVE \u2192 COMPLETED \u2192 Prescription \u2192 
D�livrance. ... ok
test_audit_log_records_action_and_ip (apps.core.tests.MediaProtectedViewTests.test_audit_log_records_action_and_ip)
SEC-LOG-01: AuditLog enregistre l'action et l'adresse IP du client. ... ok
test_kyc_document_isolation_and_path_traversal 
(apps.core.tests.MediaProtectedViewTests.test_kyc_document_isolation_and_path_traversal)
SEC-MED-02: Isolation KYC par propri�taire et rejet du path traversal. ... WARNING 2026-12-12 00:22:41,009 log 
Forbidden: /media/doctors/documents/med_cin.pdf
WARNING 2026-12-12 00:22:41,088 log Forbidden: /media/doctors/documents/../../db.sqlite3
ok
test_media_prescription_access_matrix (apps.core.tests.MediaProtectedViewTests.test_media_prescription_access_matrix)
SEC-MED-01: TD-1 MediaProtectedView sur ordonnance PDF et documents KYC. ... WARNING 2026-12-12 00:22:43,238 log 
Unauthorized: /media/prescriptions/ord_test_1.pdf
WARNING 2026-12-12 00:22:43,239 log Forbidden: /media/prescriptions/ord_test_1.pdf
WARNING 2026-12-12 00:22:43,239 log Forbidden: /media/prescriptions/ord_test_1.pdf
ok
test_anonymous_create_patient_returns_401_not_500 
(apps.patients.tests.PatientSecurityAndFernetTests.test_anonymous_create_patient_returns_401_not_500)
PAT-01: Un appel anonyme � POST /api/patients/ doit retourner 401 (jamais 500). ... WARNING 2026-12-12 00:22:44,583 
log Unauthorized: /api/patients/
ok
test_duplicate_phone_same_vs_cross_pharmacy 
(apps.patients.tests.PatientSecurityAndFernetTests.test_duplicate_phone_same_vs_cross_pharmacy)
PAT-03/04: Un t�l�phone d�j� enregistr� dans une autre officine renvoie 409 Conflict ... WARNING 2026-12-12 
00:22:46,246 log Conflict: /api/patients/
WARNING 2026-12-12 00:22:46,251 log Not Found: /api/patients/1/medical_record/
ok
test_medecin_create_patient_forbidden 
(apps.patients.tests.PatientSecurityAndFernetTests.test_medecin_create_patient_forbidden)
PAT-02: Un m�decin ne peut pas cr�er un patient (403 Forbidden). ... WARNING 2026-12-12 00:22:47,699 log Forbidden: 
/api/patients/
ok
test_medical_record_fernet_encrypted_in_raw_db 
(apps.patients.tests.PatientSecurityAndFernetTests.test_medical_record_fernet_encrypted_in_raw_db)
PAT-05: Les champs sensibles de MedicalRecord sont chiffr�s par FERNET_KEYS en SQL brut. ... ok
test_prescription_rejects_tampered_payload_empty_signature_and_fake_pdf (apps.prescriptions.tests.PrescriptionPKISecuri
tyTests.test_prescription_rejects_tampered_payload_empty_signature_and_fake_pdf)
PRE-02: Rejet payload alt�r�, signature vide et faux PDF HTML. ... WARNING 2026-12-12 00:22:50,887 log Bad Request: 
/api/prescriptions/
WARNING 2026-12-12 00:22:50,889 views Signature RSA-PSS invalide pour l'ordonnance.
WARNING 2026-12-12 00:22:50,889 log Bad Request: /api/prescriptions/
WARNING 2026-12-12 00:22:50,891 log Bad Request: /api/prescriptions/
ok
test_valid_rsa_pss_signature_pdf_and_signer_public_key_immutability (apps.prescriptions.tests.PrescriptionPKISecurityTe
sts.test_valid_rsa_pss_signature_pdf_and_signer_public_key_immutability)
PRE-01/03: Vraie signature RSA-PSS + PDF valide + SHA-256 \u2192 201 Created ; ... ok
test_verify_endpoint_requires_is_verified_and_actor_rbac 
(apps.prescriptions.tests.PrescriptionPKISecurityTests.test_verify_endpoint_requires_is_verified_and_actor_rbac)
PRE-04: verify/{hash}/ bloque anonyme (401), non-v�rifi� (403) et tiers IDOR (403). ... WARNING 2026-12-12 
00:22:54,614 log Unauthorized: /api/prescriptions/verify/hash_verify_rbac_1/
WARNING 2026-12-12 00:22:54,615 log Forbidden: /api/prescriptions/verify/hash_verify_rbac_1/
WARNING 2026-12-12 00:22:54,617 log Forbidden: /api/prescriptions/verify/hash_verify_rbac_1/
ok
test_creation_prescription_security (apps.prescriptions.tests.PrescriptionTests.test_creation_prescription_security)
Test S�curit� (RBAC) : Un pharmacien ne doit pas pouvoir prescrire. ... WARNING 2026-12-12 00:22:55,563 log Forbidden: 
/api/prescriptions/
ok
test_creation_prescription_workflow (apps.prescriptions.tests.PrescriptionTests.test_creation_prescription_workflow)
Test d'Int�gration : Le m�decin peut soumettre une prescription pour la consultation. ... ERROR 2026-12-12 
00:22:56,534 views Erreur technique lors de la v�rification PKI : Incorrect padding
WARNING 2026-12-12 00:22:56,536 log Bad Request: /api/prescriptions/
ok
test_dispensation_prescription (apps.prescriptions.tests.PrescriptionTests.test_dispensation_prescription)
Test Fonctionnel : Marquer une prescription comme d�livr�e. ... WARNING 2026-12-12 00:22:57,482 log Not Found: 
/api/prescriptions/1/dispense/
ok
----------------------------------------------------------------------
Ran 46 tests in 47.145s
OK
Destroying test database for alias 'default' ('file:memorydb_default?mode=memory&cache=shared')...
```

### 5.2 Frontend — résultat brut (exécuté, échec d'environnement)

- Commande : `npm run test` (dans `frontend/`).
- Constat préalable : `vitest` absent de `frontend/node_modules/.bin` (observé : « vitest missing ») ; dépendances déclarées dans `frontend/package.json:11,44`.
- Résultat brut :

```text
> frontend@0.0.0 test
> vitest run

node.exe : 'vitest' n'est pas reconnu en tant que commande interne
Au caractère Ligne:1 : 1
+ & "C:\Program Files\nodejs/node.exe" "C:\Program Files\nodejs/node_mo ...
+ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : NotSpecified: ('vitest' n'est ...ommande interne:String) [], RemoteException
    + FullyQualifiedErrorId : NativeCommandError
 
ou externe, un programme exécutable ou un fichier de commandes.

Exit code: 1
```

## 6. Questions à poser (points flous)

1. Souhaitez-vous que j'installe les dépendances frontend (`npm ci` / `npm install`) pour exécuter les 2 tests Vitest ? (action non destructive mais modifie `node_modules/`/lock potentiellement selon commande ; je n'ai rien installé).
2. Les tests backend doivent-ils être lancés via Docker (`docker compose exec backend ...`) plutôt que via le venv Windows local (`backend/venv_win`) pour coller à l'environnement cible ?
3. Le test `apps.payments.tests` (1 test dans le total) doit-il être détaillé fonctionnellement dans l'inventaire des exigences (prochaine étape) ? (nom de méthode non extrait individuellement dans ce livrable).
4. Les 5 fichiers frontend modifiés non committés présents sur la branche doivent-ils être exclus du périmètre test/QA ?
5. Le livrable de branche demandé initialement était `tests/cours` ; confirmation finale que `tests/strategie-istqb` est bien le nom définitif à conserver ?
