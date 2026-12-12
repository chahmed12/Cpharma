# 06 - Matrice de traçabilité

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Sources : `tests-plan/01-exigences.md` (R-001..R-023), `tests-plan/03-strategie.md`, `tests-plan/05-conception-*.md`, `tests-plan/00-inventaire.md`.
- Exécution automatisée observée (inventaire) : backend Django `46 tests OK` (`Ran 46 tests in 47.145s`, 2026-12-12) avec `config.test_settings` ; frontend `npm run test` non exécuté (vitest absent). Preuve : `tests-plan/00-inventaire.md`.
- Légende couverture : `Auto` = test automatisé existant couvre le cas nominalement/partiellement ; `Partiel` = couverture automatisée incomplète ; `Conçu` = cas conçu (step 05) sans automatisation dédiée identifiée ; `Non couvert` = aucun cas/test identifié ; `INTROUVABLE` = exigence/endpoint absent.

## 1. Matrice exigences ↔ cas ↔ couverture

| Exigence | Priorité | Niveaux/Type/Accès (stratégie) | Cas conçus (05) | Couverture actuelle | Preuve (test/code) |
|---|---|---|---|---|---|
| R-001 Inscription + OTP | P1 | U,I,S,A / F,NF,CR / G,N | TC-AUTH-001,002,003,007,008,013,014 | Partiel (auto) | `backend/apps/accounts/tests.py:62` register pharmacien ; `:88` register médecin ; `:107` admin bloqué ; `:119` mot de passe court ; `:132` doublon email ; `:302` OTP cooldown+lockout ; `:339` OTP replay ; `:364` reset 3 étapes. OTP/register-précondition non vérifiée explicitement partout = Partiel. |
| R-002 JWT cookie HttpOnly + Origin/Referer | P1 | U,I,S / NF,ST,CR / B,G,N | TC-AUTH-004,009,010,011,012,015 | Partiel (auto) | `backend/apps/accounts/tests.py:155` login cookies ; `:236` refresh sans cookie ; `:465` refresh rotation/blacklist ; `:488` cookie mutante origin non fiable. Cas Origin absent hors DEBUG/TESTING et JWT expiré en consultation : Conçu seulement. Code : `backend/apps/core/authentication.py:41-75`, `backend/config/settings.py:146-179`. |
| R-003 Authentifiée + IsVerified | P1 | U,I,S / NF,ST,CR / B,G | TC-AUTH-005 ; TC-PRES-002/003 ; TC-ACC-007 | Partiel (auto) | `backend/apps/prescriptions/tests.py:289` verify exige IsVerified/acteur ; `backend/apps/patients/tests.py:60` anonyme 401 ; `backend/apps/core/permissions.py:5-16`. Couverture non uniforme sur tous endpoints/WS (voir R-007). |
| R-004 RBAC rôles | P1 | I,S / F,NF,CR / G,N | TC-PRES-004/005/013 ; TC-ACC-002/003/005/010/011 ; TC-CONS-002/006/007 ; TC-PAY-004/006/010 | Partiel (auto) | `backend/apps/consultations/tests.py:56` création bloquée médecin ; `:222` pharmacien ne force pas ACTIVE/COMPLETED ; `:273` queue réservée médecin ; `backend/apps/prescriptions/tests.py:38` sécurité création ; `backend/apps/patients/tests.py:75` médecin create patient interdit ; `backend/apps/core/tests.py:134` media matrix ; `:178` KYC isolation/traversal. Paiements/abonnements RBAC : Conçu seulement. |
| R-005 Création consultation | P2 | U,I,S / F,CR / G,N | TC-CONS-001,002,003,014 | Partiel (auto) | `backend/apps/consultations/tests.py:42` création pharmacien ; `:69` médecin occupé ; `:204` IDs invalides 400. Cas double soumission : Conçu seulement (risque). |
| R-006 Transitions état consultation | P1 | U,I,S / F,ST,CR / B,G | TC-CONS-004,005,006,012 | Partiel (auto) | `backend/apps/consultations/tests.py:82` status update security ; `:99` workflow complet ; `:222` transitions invalides refusées. Coupure WS pendant ACTIVE non couverte (état reste ACTIVE). |
| R-007 WebRTC/WS participants autorisés | P1 | I,S / NF,ST,CR / B,G,N | TC-CONS-008,009,010,011,012,013 | Non couvert (auto WS) | Code : `backend/apps/consultations/consumers.py:95-126`, `backend/apps/consultations/routing.py:5-9`, `backend/apps/accounts/middleware.py:40-68`. Aucun test Channels/WS identifié dans `backend/apps/consultations/tests.py`. |
| R-008 Notifications temps réel | P2 | I,S / F,CR / G,N | (lié TC-CONS-001/004 côté effet) | Non couvert (auto) | Code : `backend/apps/consultations/consumers.py:6-87`, `backend/apps/prescriptions/views.py:228-235`. Pas de test automatisé de groupe/canal identifié. |
| R-009 Signature RSA-PSS + vérification + PDF/hash | P1 | U,I,S / F,NF,ST,CR / B,G,N | TC-PRES-001,002,003,004,005,006,008,009,010,011,014 | Partiel (auto) | `backend/apps/prescriptions/tests.py:50` workflow ; `:190` signature RSA-PSS valide + PDF + immutabilité clé ; `:233` payload altéré/signature vide/PDF fake rejetés. Cas JWT expiré/role précis/limites PDF exactes/10Mo non tous explicitement nommés. |
| R-010 Pas de doublon + clé immuable | P1 | U,I / NF,ST,CR / B,G | TC-PRES-007,014 | Partiel (auto) | `backend/apps/prescriptions/tests.py:190` immutabilité signer_public_key (assert) + check doublon logique (`backend/apps/prescriptions/views.py:206-210`). Idempotence réseau/retry : Conçu seulement. |
| R-011 Vérification ordonnance restreinte | P1 | I,S / F,NF,CR / G,N | TC-PRES-012,013,015 | Partiel (auto) | `backend/apps/prescriptions/tests.py:289` verify RBAC/IsVerified/acteur. Expiration ordonnance (TC-PRES-015) : Non couvert / exigence INTROUVABLE. |
| R-012 Médias protégés + contrôle d'accès | P1 | U,I,S / NF,ST,CR / B,G,N | TC-ACC-007,008,009,010,011 | Auto (partiel périmètre) | `backend/apps/core/tests.py:134` matrice accès média prescription ; `:178` isolation KYC + path traversal. Endpoint `backend/apps/core/views.py:67`, `backend/config/urls.py:13`. |
| R-013 Chiffrement données médicales Fernet | P1 | I / NF,CR / G,B | TC-ACC-006 | Auto | `backend/apps/patients/tests.py:158` vérifie SQL brut non lisible. Code : `backend/config/settings.py:21-29`, `backend/apps/patients/models.py:29-42`. |
| R-014 Validation uploads KYC | P1 | U,I / NF,ST,CR / B,G | TC-ACC-012,013 | Auto (partiel) | `backend/apps/accounts/tests.py:534` validation magic bytes/taille/UUID ; `:581` rejet spoofed + accepte PDF valide. Limite exacte 5Mo/0 octet non explicitement détaillée. |
| R-015 Anti-abus OTP/login | P1 | U,I / NF,ST,CR / B,G | TC-AUTH-006,007,008 | Auto | `backend/apps/accounts/tests.py:302` cooldown+lockout OTP ; `:404` lockout login 5 échecs ; `:430` inactif ; `:448` timing-safe. |
| R-016 Audit actions sensibles | P2 | U,I / NF,CR / G,B | (transverse) | Partiel (auto) | `backend/apps/core/tests.py:201` audit log action+IP. Couverture exhaustive actions sensibles non prouvée (A-013). |
| R-017 Paiements/abonnements cohérents | P2 | I,S,A / F,NF,CR / G,N | TC-PAY-001..013 | Conçu seulement | Aucun test automatisé paiement/abonnement trouvé (`backend/apps/payments/*tests*` absent de l'inventaire). Code : `backend/apps/payments/views.py:22-294`, `backend/apps/payments/models.py:11-119`. |
| R-018 Durcissement infra Docker/Nginx | P3 | S / NF,CR / N,G | (sanity) | Conçu seulement | Config : `docker-compose.yml:3-90`, `frontend/nginx.conf:1-51`. Pas de test automatisé headers/healthcheck. |
| R-019 Résilience signalisation WebRTC/TURN | P1 | S,I / NF,CR / N,G | TC-CONS-012,013 | Non couvert (auto) | Code front : `frontend/src/hooks/useWebRTC.ts:14-30,259-263`. TURN : `docker-compose.yml:30-42`. DTLS/SRTP/backoff non prouvé. |
| R-020 Consentements légaux tracés | P2 | I,A / NF,F,CR / G,N | (lié TC-AUTH-001 flux inscription) | Partiel (auto indirect) | Code : `backend/apps/accounts/models.py:42-63`, `backend/apps/accounts/serializers.py:173-202`. Pas de test dédié `LegalAcceptance` trouvé. |
| R-021 Expiration ordonnance (implicite) | P1 conditionnel | I,S,A / F,NF / G,N | TC-PRES-015 | Non couvert / INTROUVABLE | Aucun champ expiration (`backend/apps/prescriptions/models.py:4-38`) ni contrôle (`backend/apps/prescriptions/views.py:242-287`). |
| R-022 Dispensation / anti-sur-délivrance (implicite) | P1 conditionnel | I,S,A / F,NF,CR / G,N | TC-PAY-009 (couplage paiement) | Partiel / INTROUVABLE endpoint dédié | `backend/apps/prescriptions/models.py:34` champ `is_dispensed` ; `backend/apps/payments/views.py:155-157` met `is_dispensed=True` à confirmation paiement ; aucun endpoint dispense prescription (`backend/apps/prescriptions/views.py` recherche dispense: 0). Test existant nommé `test_dispensation_prescription` (`backend/apps/prescriptions/tests.py:67`) — **à vérifier** (présence), mais endpoint dédié INTROUVABLE. |
| R-023 Idempotence double soumission (implicite) | P1 | I,S / F,NF,ST / G,B | TC-PRES-014, TC-CONS-014 | Partiel | Doublon prescription bloqué DB/logique (`backend/apps/prescriptions/views.py:206-210`, `prescriptions/tests.py:190`) ; pas d'idempotency key HTTP. Consultation sans protection explicite idempotence. |

## 2. Couverture par domaine P1 (synthèse)

| Domaine P1 | Exigences | Couverture auto existante | Gaps principaux |
|---|---|---|---|
| Signature & vérification ordonnances | R-009,R-010,R-011,R-021,R-022,R-023 | **Partielle** (tests PKI/hash/immutabilité/RBAC verify présents) | Expiration ordonnance absente (R-021) ; endpoint dispensation dédié absent (R-022) ; idempotence retry (R-023) ; revalidation signature à la verify non prouvée ; cas limites 10Mo/hash format. |
| Contrôle d'accès dossiers/médias | R-003,R-004,R-012,R-013,R-014 | **Bonne (partielle)** | Audit lecture média/dossier non prouvé ; IsSubscribed non appliqué ; matrice complète rôles/actions non exhaustive. |
| Authentification | R-001,R-002,R-015,R-020 | **Bonne (partielle)** | JWT expiré pendant consultation (comportement WS/front) ; Origin absent hors DEBUG/TESTING cas précis ; consentements LegalAcceptance sans test dédié ; révocation tokens après reset non prouvée. |
| Disponibilité téléconsultation | R-005,R-006,R-007,R-008,R-019,R-023 | **Faible** | Aucun test WS/Channels ; coupure réseau/reconnexion ; auth WS sans IsVerified ; pas de timeout métier consultation ACTIVE ; backoff/DTLS-SRTP non testés. |

## 3. Cas imposés (suivi)

| Cas imposé | Cas conçu | Couverture | Statut |
|---|---|---|---|
| Coupure WebRTC | TC-CONS-012 | Conçu seulement | **Non couvert auto** ; code actuel retire du groupe sans transition (`backend/apps/consultations/consumers.py:121-123`). |
| Token JWT expiré en consultation | TC-AUTH-015, TC-CONS-013 | Conçu seulement | **Non couvert auto** ; access 60 min (`backend/config/settings.py:155`), WS auth au connect (`backend/apps/accounts/middleware.py:40-68`). |
| Double signature / double soumission | TC-PRES-014, TC-CONS-014 | Partiel | Prescription doublon bloquée (`backend/apps/prescriptions/views.py:206-210`) ; idempotence réseau non spécifiée. |
| Ordonnance expirée | TC-PRES-015 | Non couvert | **INTROUVABLE dans code** (`backend/apps/prescriptions/models.py:4-38`). |

## 4. Statistiques (conception)

| Indicateur | Valeur |
|---|---:|
| Exigences tracées | 23 (R-001..R-023) |
| Cas conçus (Gherkin, 05) | 70 |
| Cas avec couverture auto existante (nominale/partielle) | 28 |
| Cas conçus seulement / non couverts auto | 42 |
| Cas imposés couverts par conception | 4/4 |
| Cas imposés couverts par automatisation | 1/4 partiel (double soumission prescription côté DB) |

*Les chiffres "couverture auto" sont une estimation conservatrice basée sur le nom/ligne des tests existants (`rg def test_`) et l'inventaire ; une validation par lecture détaillée de chaque test est recommandée avant exécution.*

## 5. Limites

- Pas de modification du code ni exécution de nouveaux tests dans cette étape.
- Mapping basé sur preuves statiques (noms tests + code) ; pas une preuve d'exécution par cas.
- Frontend/WS/E2E navigateur non couverts par tests automatisés existants observés.
- R-021/R-022/R-023 restent à valider avec l'encadrant (exigences reconstruites).
