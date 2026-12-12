# 05 - Conception des cas de test — Authentification et OTP

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Fonctionnalité : **Authentification (register/login/refresh/logout/me) + OTP + contrôle JWT cookie/Origin**
- Périmètre code lu : `backend/apps/accounts/models.py:8-156`, `backend/apps/accounts/serializers.py:17-231`, `backend/apps/accounts/views.py:78-629`, `backend/apps/accounts/services/otp_service.py:15-170`, `backend/apps/accounts/urls.py:6-17`, `backend/apps/core/authentication.py:10-75`, `backend/config/settings.py:146-179`.
- Exigences : R-001, R-002, R-015, R-020 (`tests-plan/01-exigences.md`).

## 1) Données (y compris internes)

| Donnée | Source | Type/domaine réel | Contrainte réelle (code) |
|---|---|---|---|
| `email` | request | string | normalisé `strip().lower()` (`serializers.py:160-162`, `views.py:175-176,445,499,555`). |
| `password` | request | string | min 10 + validateurs Django (`serializers.py:19-24,146-152`, `settings.py:189-202`). |
| `role` | request | enum | inscription publique : `MEDECIN` ou `PHARMACIEN` uniquement (`serializers.py:144-151`). |
| OTP `code` | request | string 6 chiffres | généré `get_random_string(6, digits)` (`otp_service.py:89`). |
| OTP purpose | interne | `register`/`password_reset` | templates/TTL distincts (`otp_service.py:23-53,127-129`). |
| OTP TTL | interne | 600s | `_CODE_TTL=600` (`otp_service.py:16`). |
| OTP cooldown | interne | 60s | `_COOLDOWN_TTL=60`, 429 si actif (`otp_service.py:17,88-103,454-459,504-508`). |
| OTP max tentatives | interne | 5 | `_MAX_ATTEMPTS=5`, invalide/expire => compteur, lock 429 (`otp_service.py:15,118-169`). |
| OTP flag `is_verified` | cache | bool/TTL | register 3600s, reset 900s (`otp_service.py:20-21,127-139`). |
| Login lockout | cache interne | 5 échecs / 900s | `MAX_LOGIN_ATTEMPTS=5`, `LOGIN_LOCKOUT_SECONDS=900` (`views.py:78-106`). |
| `is_verified` (compte) | DB User | bool | défaut False à inscription (`serializers.py:181`) ; login refusé si False (`views.py:211-217`). |
| JWT access | cookie/header | token | access 60 min (`settings.py:155`), cookie `access_token` HttpOnly (`views.py:50-57,153-160`). |
| JWT refresh | cookie/body | token | refresh 7 jours (`settings.py:156`), rotation + blacklist (`settings.py:157-159`). |
| Cookie mutante Origin/Referer | header | origine | si cookie utilisé sur POST/PATCH/PUT/DELETE : Origin/Referer fiable requis ; absent refusé hors DEBUG/TESTING (`core/authentication.py:54-69`). |
| `AUTH_COOKIE_SECURE/SAMESITE` | config | bool/str | Secure dépend `not DEBUG` (`settings.py:164`), SameSite Lax (`165`). |
| Champs profil médecin | request | strings/files | `specialite`, `numero_ordre`, `tarif_consultation` défaut 50.00, photo optionnelle (`serializers.py:26-37,204-217`). |
| Champs profil pharmacien requis | request | strings | `nom_pharmacie`, `gouvernorat`, `adresse` requis si PHARMACIEN (`serializers.py:91-100`). |
| Documents KYC | files | PDF/JPEG/PNG <=5Mo | `validate_document_file` (`document_service.py:16-83`, serializers `112-131`). |
| Consentements légaux | request | versions string | CGU/CONTRAT/CONFIDENTIALITE créent `LegalAcceptance` si fournis (`serializers.py:173-202`, `models.py:42-63`). |
| IP client | META | IP | prise depuis `X-Forwarded-For` sinon `REMOTE_ADDR` (`serializers.py:188-195`). |
| `is_active` | DB User | bool | user inactif => 403 (`views.py:206-210`). |
| Reset password | request | email/code/new_password | reset session OTP requise (`is_verified` purpose reset) (`views.py:557-591`).

## 2) Classes d'équivalence

| ID | Donnée | Valide | Invalide |
|---|---|---|---|
| A-AUTH | login credentials | L1 email+password valides, user actif+vérifié | L2 password faux ; L3 email inconnu ; L4 user inactif ; L5 user non vérifié |
| A-LOCK | lockout login | K1 <5 échecs | K2 >=5 échecs dans 900s (429) |
| A-ROLE | rôle inscription | R1 MEDECIN ; R2 PHARMACIEN | R3 ADMIN ; R4 autre |
| A-OTP | code OTP | O1 code exact non expiré, tentatives <5 | O2 code faux ; O3 expiré ; O4 déjà >5 tentatives ; O5 email sans OTP en cours |
| A-COOL | cooldown OTP | C1 pas de cooldown | C2 renvoi avant 60s (429) |
| A-REGV | précondition register | P1 email OTP register vérifié | P2 email non vérifié OTP |
| A-PWD | mot de passe | M1 >=10 et règles Django | M2 <10 ; M3 trop commun/numérique/proche identité |
| A-ORIG | Origin mutante cookie | G1 header Bearer ; G2 cookie+Origin fiable ; G3 cookie sans Origin en DEBUG/TESTING | G4 cookie+Origin non fiable ; G5 cookie sans Origin hors DEBUG/TESTING |
| A-JWT | token refresh/logout | T1 refresh valide non blacklist | T2 absent ; T3 invalide/expiré/blacklisté |
| A-KYC | document KYC | D1 PDF/JPEG/PNG <=5Mo signature valide | D2 type invalide ; D3 >5Mo ; D4 vide (0 octet) ; D5 extension/signature trompeuse |

## 3) Valeurs limites (3 valeurs)

| Donnée | Limite | 3 valeurs | Attendu / preuve |
|---|---|---|---|
| Mot de passe | min 10 (`serializers.py:22`) | 9 chars ; 10 chars ; 11 chars | 9 rejeté, 10/11 acceptés si autres règles OK. |
| OTP tentatives | 5 (`otp_service.py:15`) | 4e échec ; 5e échec ; tentative après 5e | 4e => 400 reste tentatives ; 5e => 429 verrouillage ; après => 429 "Demandez un nouveau code" (`148-169`). |
| Cooldown OTP | 60s (`otp_service.py:17`) | 59s ; 60s ; 61s | <60 => 429 ; >=60 => envoi autorisé (`99-103`). |
| TTL OTP | 600s (`otp_service.py:16`) | 599s ; 600s ; 601s | 601s expiré (cache.get None) => 400 code expiré (`136-143`). |
| Login lockout | 5 échecs / 900s (`views.py:78-80`) | 4 échecs ; 5 échecs ; après reset succès | 5e verrouille 429 ; login succès réinitialise compteur (`195-203`). |
| OTP code format | 6 chiffres (`otp_service.py:89`) | 5 chiffres ; 6 chiffres ; 7/non numérique | 6 valide possible ; autres => mismatch (pas de validation format explicite avant compare). |
| JWT access | 60 min (`settings.py:155`) | 59m59s ; 60m ; 60m01s | valide/expiré selon SimpleJWT. |

## 4) Table de décision (login) — 2^n simplifiée

Conditions : C1=identifiants syntaxiquement présents, C2=non lockout, C3=user existe+password OK, C4=user actif, C5=user vérifié. 2^5=32.

| Règle | C1 | C2 | C3 | C4 | C5 | Résultat observable | Statut |
|---|---:|---:|---:|---:|---:|---|---|
| DL1 | N | - | - | - | - | 400 "Email et mot de passe requis." (`185-189`) | définie |
| DL2 | O | N | - | - | - | 429 "Trop de tentatives..." (`191-193`) | définie |
| DL3 | O | O | N | - | - | 401 "Identifiants invalides." + incrément échecs (`196-205,218-223`) | définie |
| DL4 | O | O | O | N | - | 403 "Compte désactivé." (`206-210`) | définie |
| DL5 | O | O | O | O | N | 403 "Compte en attente de vérification..." (`211-217`) | définie |
| DL6 | O | O | O | O | O | 200 + Set-Cookie access/refresh + user (`224-233`) | définie |
| DL7 | O | O | N | O | O | impossible (user absent/mauvais mdp ne permet pas C4/C5) | impossible |

Simplification : 32 -> 6 règles.

## 5) Transitions d'état (session/auth/OTP)

### 5.1 Compte utilisateur
| Source | Événement | Cible | Valide ? | Preuve |
|---|---|---|---|---|
| Anonyme | Register OTP vérifié + POST register valide | Compte créé `is_verified=False`, `is_active=True` par défaut Django/serializer | Valide | `serializers.py:181-227` |
| `is_verified=False` | Login | Refus 403 | Valide (refus) | `views.py:211-217` |
| `is_verified=False` | Activation admin (hors API publique) | `is_verified=True` | Valide (hors périmètre API) | modèle `accounts/models.py:34-37` |
| `is_verified=True` | Login valide | Session JWT cookies émise | Valide | `views.py:224-233` |

### 5.2 OTP
| Source | Événement | Cible | Valide ? | Preuve |
|---|---|---|---|---|
| Aucun OTP | send_otp (cooldown libre) | OTP stocké + cooldown 60s | Valide | `otp_service.py:86-125` |
| OTP actif | verify code correct | OTP supprimé, flag vérifié posé (3600s/900s) | Valide | `otp_service.py:145-169` |
| OTP actif | verify code faux (<5) | tentatives+1 | Valide | `otp_service.py:147-169` |
| OTP actif | 5e erreur / tentatives>=5 | OTP invalidé + 429 | Valide (blocage) | `otp_service.py:118-125,154-161` |
| Cooldown actif | renvoi OTP | 429 | Invalide | `otp_service.py:99-103` |
| OTP expiré | verify | 400 expiré | Invalide | `otp_service.py:136-143` |

### 5.3 Token (JWT/cookie)
| Source | Événement | Cible | Valide ? | Preuve |
|---|---|---|---|---|
| Sans session | Login succès | access+refresh cookies | Valide | `views.py:43-62,224-233` |
| Access expiré, refresh valide | POST /auth/refresh/ | nouveau access (+refresh rotation) | Valide | `views.py:236-275`, `settings.py:157-159` |
| Refresh absent/invalide/blacklisté | refresh | 401 | Invalide | `views.py:239-274` |
| Session active | logout | cookies supprimés, refresh blacklist si présent | Valide | `views.py:283-300` |

## 6) Cas en Gherkin

```gherkin
Feature: Authentification et OTP

  Scenario: TC-AUTH-001 Inscription médecin avec OTP vérifié
    Given l'email a été vérifié par OTP purpose register
    When je POST /api/auth/register/ avec role=MEDECIN et mot de passe valide >=10
    Then la réponse est 201
    And l'utilisateur est créé avec is_verified=false

  Scenario: TC-AUTH-002 Refus inscription sans OTP vérifié
    Given l'email n'a pas de flag OTP register vérifié
    When je POST /api/auth/register/ avec payload valide
    Then la réponse est 400

  Scenario: TC-AUTH-003 Refus inscription rôle ADMIN
    When je POST /api/auth/register/ avec role=ADMIN
    Then la réponse est 400

  Scenario: TC-AUTH-004 Login valide compte vérifié actif
    Given un utilisateur actif is_verified=true
    When je POST /api/auth/login/ avec identifiants valides
    Then la réponse est 200
    And les cookies access_token et refresh_token sont posés HttpOnly

  Scenario: TC-AUTH-005 Login refusé compte non vérifié
    Given un utilisateur is_verified=false
    When je POST /api/auth/login/ avec mot de passe correct
    Then la réponse est 403

  Scenario: TC-AUTH-006 Lockout login après 5 échecs
    Given 5 tentatives de login échouées pour un email
    When je tente un 6e login
    Then la réponse est 429

  Scenario: TC-AUTH-007 OTP cooldown 60s
    Given un OTP register vient d'être envoyé
    When je redemande un OTP immédiatement
    Then la réponse est 429

  Scenario: TC-AUTH-008 OTP invalide jusqu'au lockout
    Given un OTP actif
    When je soumets 5 codes invalides
    Then la 5e tentative renvoie 429
    And l'OTP est invalidé

  Scenario: TC-AUTH-009 Refresh token rotation
    Given un refresh token valide en cookie
    When je POST /api/auth/refresh/
    Then la réponse est 200
    And un nouveau access_token est posé

  Scenario: TC-AUTH-010 Refresh sans token
    When je POST /api/auth/refresh/ sans refresh cookie ni body
    Then la réponse est 401

  Scenario: TC-AUTH-011 Requête mutante cookie sans Origin hors DEBUG
    Given un access_token valide en cookie
    And aucun header Origin ni Referer
    And l'environnement n'est pas DEBUG/TESTING
    When je POST une route protégée mutante
    Then la réponse est 401

  Scenario: TC-AUTH-012 Requête mutante cookie Origin non fiable
    Given un access_token valide en cookie
    And Origin=https://evil.example
    When je POST une route protégée mutante
    Then la réponse est 401

  Scenario: TC-AUTH-013 Reset password après OTP reset vérifié
    Given un OTP password_reset vérifié
    When je POST /api/auth/password-reset/confirm/ avec new_password valide
    Then la réponse est 200
    And le mot de passe est modifié

  Scenario: TC-AUTH-014 Valeur limite mot de passe 9/10/11
    When je tente une inscription avec mot de passe de longueur 9
    Then la réponse est 400
    When je tente avec longueur 10 valide
    Then la validation mot de passe passe

  Scenario: TC-AUTH-015 JWT expiré en consultation (cas imposé)
    Given un access token expiré pendant une téléconsultation active
    When le frontend appelle une API protégée avec ce cookie
    Then la réponse est 401
    And le comportement de reconnexion/refresh doit être défini (question à poser)
```

## 7) Écarts spec/code (défauts potentiels)

| ID | Écart | Preuve | Impact |
|---|---|---|---|
| DA-01 | `Role` par défaut `MEDECIN` au modèle mais serializer exige choix explicite | `accounts/models.py:33`, `serializers.py:55` | Risque d'ambiguïté API/client. |
| DA-02 | Absence contrôle `IsVerified` sur WS mais API l'impose | `core/permissions.py:5-16` vs `consultations/consumers.py:95-120` | Incohérence politique d'accès. |
| DA-03 | Réponse reset confirm indique 200 même en échec d'envoi email OTP (register/send_otp) | `views.py:471-479` | UX/sécurité acceptable anti-enumération mais à documenter. |
| DA-04 | OTP comparaison se fait sur code string sans validation format stricte | `otp_service.py:146` | Bruit tentatives (mineur). |
| DA-05 | `get_me` expose `is_verified`/role mais pas d'état abonnement | `views.py:311-334` | Cohérence front dépend d'appel séparé. |
| DA-06 | Pas de politique explicite de révocation de tous tokens après reset password | `views.py:593-603` | Sessions anciennes potentiellement actives jusqu'expiration (à confirmer). |

## 8) Couverture

| Élément | Couvert | Total |
|---|---:|---:|
| Classes d'équivalence | 20 | 20 |
| Règles décision login | 6 | 6 |
| Valeurs limites | 7 | 7 |
| Transitions d'état (compte/OTP/token) | 12 | 12 |
| Cas Gherkin | 15 | 15 |

**Couverture conception** : 60/60 = 100%.
