# 04 - Analyse statique

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Périmètre : analyse statique sur code existant (backend Django/DRF, frontend React/TS). **Aucune modification du code de production.** Aucune installation effectuée.
- Outils demandés (pylint, flake8, bandit, radon, eslint) : **non installés/configurés localement** (voir sorties brutes). Accord requis avant installation en environnement de dev.

## 1. Outils déjà configurés / disponibles — exécution

### 1.1 Vérification présence outils demandés (brut)

Commande :
```powershell
cd backend; .\venv_win\Scripts\python.exe -m pip show pylint flake8 bandit radon ruff
```
Sortie brute :
```text
.\venv_win\Scripts\python.exe : WARNING: Package(s) not found: bandit, flake8, pylint, radon, ruff
Au caractère Ligne:1 : 53
+ ... ma\backend; .\venv_win\Scripts\python.exe -m pip show pylint flake8 b ...
+                 ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : NotSpecified: (WARNING: Packag...nt, radon, ruff:String) [], RemoteException
    + FullyQualifiedErrorId : NativeCommandError
 
Exit code: 1
```

Commande :
```powershell
cd frontend; if (Test-Path node_modules\.bin\eslint.cmd) { "eslint present" } else { "eslint missing" }; if (Test-Path node_modules\.bin\tsc.cmd) { "tsc present" } else { "tsc missing" }
```
Sortie brute :
```text
eslint missing
tsc missing
```

Commande :
```powershell
cd frontend; npx eslint --version
```
Sortie brute :
```text
node.exe : 'eslint' n'est pas reconnu en tant que commande interne
Au caractère Ligne:1 : 1
+ & "C:\Program Files\nodejs/node.exe" "C:\Program Files\nodejs/node_mo ...
+ ~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
    + CategoryInfo          : NotSpecified: ('eslint' n'est ...ommande interne:String) [], RemoteException
    + FullyQualifiedErrorId : NativeCommandError
 
ou externe, un programme exécutable ou un fichier de commandes.
Exit code: 1
```

### 1.2 Outils/configurations réellement exécutables (brut)

#### Django system check (configuré par le projet)
Commande :
```powershell
cd backend
$env:USE_SQLITE='True'; $env:SECRET_KEY='test-secret-key-ci'; $env:DEBUG='True'; $env:FERNET_KEY='cwEqtI7X7R9mK9vRb0E8e2g9e3XGszJwWfFqOa_gY7Q='; $env:TESTING='True'
.\venv_win\Scripts\python.exe manage.py check --settings=config.test_settings
```
Sortie brute :
```text
System check identified no issues (0 silenced).
```

#### Django migrations check (configuré, cohérence modèle/migrations)
Commande :
```powershell
cd backend
$env:USE_SQLITE='True'; $env:SECRET_KEY='test-secret-key-ci'; $env:DEBUG='True'; $env:FERNET_KEY='cwEqtI7X7R9mK9vRb0E8e2g9e3XGszJwWfFqOa_gY7Q='; $env:TESTING='True'
.\venv_win\Scripts\python.exe manage.py makemigrations --check --dry-run --settings=config.test_settings
```
Sortie brute :
```text
No changes detected
```

#### Compilation Python (syntaxe/bytecode) — outil stdlib
Commande :
```powershell
cd backend
$env:USE_SQLITE='True'; $env:SECRET_KEY='test-secret-key-ci'; $env:DEBUG='True'; $env:FERNET_KEY='cwEqtI7X7R9mK9vRb0E8e2g9e3XGszJwWfFqOa_gY7Q='; $env:TESTING='True'
.\venv_win\Scripts\python.exe -m compileall -q apps config
```
Sortie brute :
```text
(no output, exit code 0)
```

#### Frontend (outils configurés mais dépendances absentes) — brut
Commande : `npm run test` (déjà exécuté en inventaire, `tests-plan/00-inventaire.md`)
Sortie brute :
```text
> frontend@0.0.0 test
> vitest run

node.exe : 'vitest' n'est pas reconnu en tant que commande interne
...
Exit code: 1
```

### 1.3 Accord requis (installation dev)

Pour lancer les outils demandés non présents, j'ai besoin de votre accord explicite pour installer en environnement de dev (pas de modif code prod) :
- Backend (venv) : `pylint`, `flake8`, `bandit`, `radon` (et éventuellement `ruff`).
- Frontend : `npm ci` (pour disposer d'`eslint`/`vitest`/`tsc` déjà déclarés dans `frontend/package.json:6-12,21-44`) ; ou installation globale locale. 

Aucune installation n'a été faite.

## 2. Complexité cyclomatique V(G) (calcul détaillé : décisions + 1)

Méthode : V(G) = nombre de points de décision + 1. Points de décision comptés : `if`, `elif`, `for`, `while`, `except`, `and`, `or`, expression ternaire `if/else` en expression, compréhension conditionnelle. Chaque occurrence est comptée.

### 2.1 Fonctions / méthodes avec V(G) > 10

| Fonction | Fichier:ligne | Décisions (détail) | V(G) |
|---|---|---|---:|
| `PrescriptionViewSet.create` | `backend/apps/prescriptions/views.py:127` | `if role!=MEDECIN` (+1) ; `if err_resp` (+1) ; `if not signature or not client_hash` (+1 if, +1 or) ; `if pdf_file` (+1) ; `if pdf_err` (+1) ; `if not hasattr(...) or not medecin.doctorprofile` (+1 if, +1 or) ; `if not public_key_b64` (+1) ; `except Exception` (+1) ; `if not is_valid` (+1) ; `if not consultation_id` (+1) ; `except Consultation.DoesNotExist` (+1) ; `if consultation.medecin_id != medecin.id` (+1) ; `if consultation.status not in [ACTIVE, COMPLETED]` (+1) ; `if Prescription.objects.filter(...).exists()` (+1) = **16 décisions** | **17** |
| `CookieJWTAuthentication.authenticate` | `backend/apps/core/authentication.py:41` | `if header is None` (+1) ; `if raw_token is None` (+1) ; `if using_cookie and request.method in MUTATING_METHODS` (+1 if, +1 and) ; `if origin is not None` (+1) ; `if not _is_trusted_origin(...)` (+1) ; `elif not getattr(settings,"DEBUG",False) and not getattr(settings,"TESTING",False)` (+1 elif, +1 and, +1 and) ; `except (InvalidToken, TokenError)` (+1) = **10 décisions** | **11** |

### 2.2 Fonctions proches du seuil (information)

| Fonction | Fichier:ligne | Décisions | V(G) |
|---|---|---:|---:|
| `detect_mime_from_bytes` | `backend/apps/core/services/document_service.py:25` | `if magic is not None` (+1) ; `if startswith %PDF-` (+1) ; `if JPEG` (+1) ; `if PNG` (+1) ; `if startswith html/script` (+1) ; `if startswith svg or (startswith xml and <svg in slice)` (+1 if, +1 or, +1 and) = 8 | 9 |
| `login` (vue) | `backend/apps/accounts/views.py:169` | `if not email or not password` (+2) ; `if _is_login_locked` (+1) ; `if user is None` (+1) ; `if inactive_user is not None` (+1) ; `if locked` (+1) = 6 | 7 |
| `_is_authorized_for_media` | `backend/apps/core/views.py:37` | `if is_superuser or role==ADMIN` (+2) ; 4x `if clean_path.startswith(...)` (+4) = 6 | 7 |

### 2.3 Interprétation
- `PrescriptionViewSet.create` (`backend/apps/prescriptions/views.py:127-240`) concentre validation d'entrée, contrôle rôle, validation PDF/hash, vérification PKI, contrôle consultation, contrôle doublon, création, audit, notification. V(G)=17 => risque de défaut de branchement élevé ; difficile à tester exhaustivement (chemins combinatoires).
- `CookieJWTAuthentication.authenticate` (`backend/apps/core/authentication.py:41-75`) est un point de sécurité critique (auth + anti-CSRF). V(G)=11 > 10 justifie des tests de branches dédiés (cookie/header, mutating/non-mutating, origin fiable/non fiable/absente, DEBUG/TESTING).

## 3. WMC (Weighted Methods per Class) — classes principales

Définition utilisée : WMC = somme des V(G) des méthodes de la classe (McCabe par méthode). Calcul manuel.

| Classe | Fichier:ligne | Méthodes (V(G)) | WMC |
|---|---|---|---:|
| `PrescriptionViewSet` | `backend/apps/prescriptions/views.py:105` | `get_queryset` (3: if ADMIN +1, if PHARMACIEN +1) ; `create` (17) ; `verify` (5: except DoesNotExist +1, if not (superuser or ADMIN or is_actor) => +1 if +1 or +1 or) | **25** |
| `ConsultationViewSet` | `backend/apps/consultations/views.py:32` | `get_queryset` (4: if ADMIN +1, elif MEDECIN +1, if status_filter +1) ; `_validate_patient_id` (4: if not +1, except +1, if not exists +1) ; `_validate_medecin` (5: if not +1, except +1, if no profile +1, if not ONLINE +1) ; `perform_create` (2: if role!=PHARMACIEN +1) ; `update_status` (7: if not participant +1, if invalid status +1, if invalid transition +1, if ACTIVE/COMPLETED and not medecin (+2), if ACTIVE +1) ; `queue` (2: if role!=MEDECIN +1) | **24** |
| `OTPService` | `backend/apps/accounts/services/otp_service.py:55` | `_code_key` (1) ; `_attempts_key` (1) ; `_cooldown_key` (1) ; `_verified_key` (2) ; `cooldown_remaining` (2) ; `generate_and_send` (3) ; `verify` (6: if attempts>=max +1, if cached and code and compare_digest (+3), if new_attempts>=max +1) ; `mark_verified` (2: ternaire) ; `is_verified` (1) ; `clear_verified` (1) | **20** |
| `PatientViewSet` | `backend/apps/patients/views.py:12` | `create` (5: if telephone +1, if existing +1, if same_pharmacy or ADMIN (+2)) ; `get_permissions` (5: if action mutante +1, if not user or not auth (+2), if role!=PHARMACIEN +1) ; `get_queryset` (5: if ADMIN +1, elif PHARMACIEN +1, elif MEDECIN +1, if query +1) ; `medical_record` (1) | **16** |
| `WebRTCConsumer` | `backend/apps/consultations/consumers.py:89` | `connect` (4: if anonymous +1, except DoesNotExist +1, if not participant +1) ; `disconnect` (2) ; `receive` (5: except JSON +1, if chat +1, if not content +1, if type not allowed +1) ; `save_chat_message` (1) ; `chat_message` (2) ; `webrtc_signal` (2) | **16** |
| `QueueConsumer` | `backend/apps/consultations/consumers.py:6` | `connect` (5: if anonymous +1, if MEDECIN +1, if PHARMACIEN +1) ; `disconnect` (5: if has group +1, if has user and not anonymous and PHARMACIEN (+3)) ; 4 handlers x 1 | **14** |
| `MediaProtectedView` | `backend/apps/core/views.py:67` | `get` (6: if not clean_path +1, if not authorized +1, if outside root +1, if not file +1, if USE_X_ACCEL_REDIRECT +1) | **6** (classe simple, mais logique sensible déportée en `_is_authorized_for_media` V(G)=7, `_normalize_media_path` V(G)=5) |

## 4. Alertes (classement : défaut / maintenabilité / bruit)

| # | Classement | Constat | Preuve | Recommandation |
|---|---|---|---|---|
| A1 | **Défaut potentiel** | Endpoint dispensation annoncé mais absent : pas d'action `dispense`/`is_dispensed` côté API. | `README.md:54` annonce blocage sur-délivrance ; `backend/apps/prescriptions/models.py:34` a `is_dispensed` ; `backend/apps/prescriptions/views.py` : aucune route/action dispense (recherche `dispense` = 0 résultat). | Implémenter ou retirer exigence ; tester idempotence/rejeu. |
| A2 | **Défaut potentiel** | Aucune expiration d'ordonnance (durée de validité). | `backend/apps/prescriptions/models.py:4-38` : pas de `expires_at/valid_until` ; `backend/apps/prescriptions/views.py:242-287` ne vérifie pas la validité temporelle. | Ajouter règle métier + test. |
| A3 | **Défaut potentiel** | `WebRTCConsumer` n'applique pas `IsVerified` (seulement authentifié + participant). | `backend/apps/consultations/consumers.py:95-120` ; garde `IsVerified` existe pourtant (`backend/apps/core/permissions.py:5-16`). | Aligner avec politique d'accès. |
| A4 | **Défaut potentiel (contrat doc/code)** | CSP annoncée "sans exécution inline" mais `style-src 'unsafe-inline'`. | `README.md:46` vs `frontend/nginx.conf:11`. | Corriger doc ou CSP. |
| A5 | **Défaut potentiel (contrat doc/code)** | Versions annoncées incohérentes (React 18/Django 5 vs React 19.2.4/Django 4.2.9). | `README.md:15-16,60-61` vs `frontend/package.json:16-18`, `backend/requirements.txt:12`. | Mettre à jour README. |
| A6 | **Maintenabilité** | `PrescriptionViewSet.create` trop complexe (V(G)=17, ~113 lignes). | `backend/apps/prescriptions/views.py:127-240`. | Extraire validation/signature/persistence/notification en services testables. |
| A7 | **Maintenabilité** | `CookieJWTAuthentication.authenticate` V(G)=11 sur composant sécurité critique. | `backend/apps/core/authentication.py:41-75`. | Isoler contrôle d'origine / extraction cookie en helpers testés unitairement. |
| A8 | **Maintenabilité** | Duplication logique OTP reset/verify entre vues (vérif champs, cooldown, appel service). | `backend/apps/accounts/views.py:441-560`. | Factoriser réponses/contrôles communs. |
| A9 | **Maintenabilité** | Absence d'outils lint/sécurité/complexité en CI local (pylint/flake8/bandit/radon/eslint non installés). | Sorties brutes §1.1 ; CI n'exécute que build + Django tests (`.github/workflows/ci.yml:24-52`). | Ajouter job lint/SAST/complexité. |
| A10 | **Bruit** | Warnings Django `Unauthorized/Bad Request/Forbidden` pendant les tests = comportement attendu. | Sortie brute tests `tests-plan/00-inventaire.md` (ex. `WARNING ... Unauthorized: /api/auth/me/`). | Normal pour tests négatifs ; pas un défaut. |
| A11 | **Bruit** | Warning `Incorrect padding` dans log test PKI = cas négatif attendu. | Sortie brute `tests-plan/00-inventaire.md` (`ERROR ... Erreur technique lors de la vérification PKI : Incorrect padding` dans test création prescription). | Bruit de log attendu si test couvre entrée invalide ; à confirmer par assertion du test. |
| A12 | **Bruit** | `py_compile/compileall` et `manage.py check` propres. | §1.2 sorties brutes (`System check identified no issues (0 silenced).`, `No changes detected`, exit 0). | Pas d'alerte. |

## 5. Défauts qu'un outil ne voit PAS (comparaison code vs spécification)

Ces défauts sont métier/sécurité de spécification : un linter/SAST générique ne les détecte pas sans règles métier.

| # | Domaine | Spécification attendue (reconstruite) | Constat code | Preuve |
|---|---|---|---|---|
| D1 | Permissions par rôle | Seuls les acteurs autorisés accèdent aux actions sensibles (et comptes vérifiés). | Règles globalement présentes en API, mais WS WebRTC ne vérifie pas `IsVerified` (auth + participant seulement). Un compte non vérifié (cas anormal) pourrait participer au signaling. | Spec : `README.md:45`, `backend/apps/core/permissions.py:5-16`. Code : `backend/apps/consultations/consumers.py:95-120` (pas de contrôle `is_verified`). |
| D2 | Permissions par rôle / flux métier | La dispensation doit être réalisée par pharmacien autorisé et tracer l'action. | `is_dispensed` existe au modèle et `AuditLog.Action.PRESCRIPTION_DISPENSED` existe, mais aucun endpoint/action de dispensation. | `backend/apps/prescriptions/models.py:34` ; `backend/apps/core/models.py:28` ; absence dans `backend/apps/prescriptions/views.py`. |
| D3 | Durée de validité | Une ordonnance doit avoir une validité temporelle contrôlable (expiration). | Aucun champ de date d'expiration, aucune vérification dans `verify`/création/dispensation. | `backend/apps/prescriptions/models.py:4-38` ; `backend/apps/prescriptions/views.py:242-287`. Spec expiration : INTROUVABLE. |
| D4 | États d'ordonnance | L'ordonnance devrait suivre des états métier explicites (émise, vérifiée, délivrée, expirée, annulée ?). | Seulement `is_valid` (signature) + `is_dispensed` (booléen) ; pas de machine d'état, pas d'état "expirée/annulée". | `backend/apps/prescriptions/models.py:23-35` ; comparaison aux états consultation bien modélisés (`backend/apps/consultations/models.py:7-12`). |
| D5 | États consultation / disponibilité téléconsultation | Une consultation ACTIVE doit gérer coupure/reconnexion/timeout. | `disconnect` WS retire du groupe mais ne met pas à jour l'état consultation ; pas de timeout métier. | `backend/apps/consultations/consumers.py:121-123` ; transitions API `backend/apps/consultations/views.py:20-151`. |
| D6 | Authentification / session | Un JWT expiré pendant consultation doit avoir un comportement défini (refresh, reconnexion WS). | Access token 60 min (`backend/config/settings.py:155`) ; middleware WS valide au `connect` seulement (`backend/apps/accounts/middleware.py:40-68`) ; pas de politique de réauth WS. | `backend/config/settings.py:154-160` ; `backend/apps/accounts/middleware.py:40-68`. |
| D7 | Permissions par rôle / données | Un patient d'une autre officine ne doit pas fuiter (même existence). | Code renvoie 409 générique "déjà enregistré dans une autre officine" (volontaire, mais fuite d'existence à évaluer). | `backend/apps/patients/views.py:31-39` ; test `backend/apps/patients/tests.py:91-157` valide 409 sans données médicales. Décision métier à confirmer. |
| D8 | Intégrité métier | Double soumission / rejeu de création ordonnance. | Contrainte OneToOne + contrôle applicatif existent ; pas d'idempotency key côté API pour retries réseau. | `backend/apps/prescriptions/models.py:11-15` ; `backend/apps/prescriptions/views.py:206-210`. |
| D9 | Traçabilité | "Toutes les actions sensibles" auditées. | Audit présent pour certaines actions (login, création/vérification prescription, statut consultation), mais matrice exhaustive non prouvée (lecture dossier, dispensation, échecs sensibles). | `backend/apps/core/models.py:16-35` ; usages `log_action` dans vues ; dispensation absente. |

## 6. Limites de cette analyse

- Pas d'exécution pylint/flake8/bandit/radon/eslint (non installés) => pas de rapport SAST/lint/complexité automatisé.
- V(G) calculé manuellement sur les fichiers critiques lus ; pas une couverture complète du dépôt.
- WMC calculé sur classes principales sélectionnées (risque/centralité).
- Les défauts "spec vs code" dépendent d'exigences reconstruites (`tests-plan/01-exigences.md`) à valider.
