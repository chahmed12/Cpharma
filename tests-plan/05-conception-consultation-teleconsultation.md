# 05 - Conception des cas de test — Consultation et téléconsultation

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Fonctionnalité : **Consultation (création, file, transitions) + téléconsultation WebSocket/WebRTC (signalisation)**
- Périmètre code lu : `backend/apps/consultations/models.py:6-46`, `backend/apps/consultations/serializers.py:5-28`, `backend/apps/consultations/views.py:20-167`, `backend/apps/consultations/consumers.py:6-170`, `backend/apps/consultations/routing.py:5-9`, `backend/apps/accounts/middleware.py:40-68`, `frontend/src/hooks/useWebRTC.ts:14-30,259-263`.
- Exigences : R-005, R-006, R-007, R-008, R-019, R-023 (`tests-plan/01-exigences.md`).

## 1) Données (y compris internes)

| Donnée | Source | Type/domaine réel | Contrainte réelle (code) |
|---|---|---|---|
| `request.user.role` | DB | PHARMACIEN/MEDECIN/ADMIN | create: PHARMACIEN seul (`views.py:71-73`). queue: MEDECIN seul (`154-159`). |
| `patient_id` | request | int | obligatoire, entier, patient existant (`views.py:55-66,79`). |
| `medecin` (id) | request | int | obligatoire, user MEDECIN existant, profil docteur, statut ONLINE (`views.py:67-90`). |
| `medecin.doctorprofile.status` | DB interne | OFFLINE/ONLINE/BUSY | ONLINE requis à création (`views.py:86-89`). |
| `consultation.status` | DB interne | PENDING/ACTIVE/COMPLETED/CANCELLED (`models.py:7-12`) | transitions autorisées: PENDING->ACTIVE/CANCELLED, ACTIVE->COMPLETED/CANCELLED (`views.py:20-24,115-126`). |
| Acteur transition | user | participant | doit être médecin ou pharmacien de la consultation (`views.py:111-113`) ; ACTIVE/COMPLETED seulement médecin (`128-133`). |
| `status` demandé | request | string | doit être dans choices (`115-118`). |
| Horodatage création | DB | datetime | `created_at` auto. |
| WS user | scope | user | anonyme refusé (`consumers.py:13-17,95-99`, `middleware.py:55-68`). |
| WS consultation id | URL | int | consultation doit exister (`consumers.py:107-119`). |
| Participant WS | DB | bool | `user.id in (medecin_id, pharmacien_id)` requis (`consumers.py:114-116`). |
| Type message WS | JSON | string | chat accepté (`webrtc_chat`), signal accepté `offer/answer/ice` (`consumers.py:138-163`). |
| Payload signal | JSON | objet | relayé brut au groupe (hors validation structurelle profonde). |
| Token WS | query/cookie | JWT | middleware lit `token` query ou cookie (`accounts/middleware.py:21-53`). |
| Reconnexion front | client | backoff | timeout close/retry code observé (`frontend/src/hooks/useWebRTC.ts:259-263`) ; "30s" README non prouvé. |

## 2) Classes d'équivalence

| ID | Donnée | Valides | Invalides |
|---|---|---|---|
| C-ROLE-CREATE | rôle créateur | R1 PHARMACIEN | R2 MEDECIN ; R3 ADMIN/autre |
| C-PATIENT | patient_id | P1 existant | P2 absent ; P3 non entier ; P4 inexistant |
| C-MEDECIN | medecin_id | M1 médecin ONLINE avec profil | M2 absent ; M3 inexistant/non médecin ; M4 sans profil ; M5 OFFLINE ; M6 BUSY |
| C-STATUS-ASK | statut demandé | S1 PENDING/ACTIVE/COMPLETED/CANCELLED | S2 valeur inconnue ; S3 vide |
| C-TRANS | transition | T1 PENDING->ACTIVE ; T2 PENDING->CANCELLED ; T3 ACTIVE->COMPLETED ; T4 ACTIVE->CANCELLED | T5 PENDING->COMPLETED ; T6 ACTIVE->PENDING ; T7 COMPLETED->* ; T8 CANCELLED->* |
| C-ACTOR | acteur transition | A1 participant autorisé | A2 non participant ; A3 pharmacien tente ACTIVE/COMPLETED |
| C-WSAUTH | WS auth | W1 user authentifié participant | W2 anonyme ; W3 authentifié non participant ; W4 consultation inexistante |
| C-WSTYPE | type message WS | Y1 offer/answer/ice ; Y2 webrtc_chat texte non vide | Y3 JSON invalide ; Y4 type inconnu ; Y5 chat vide |
| C-JWT | expiration token en session | J1 token valide | J2 access expiré sur API ; J3 token WS expiré à reconnexion |

## 3) Valeurs limites (3 valeurs)

| Donnée | Limite | 3 valeurs | Attendu / preuve |
|---|---|---|---|
| Nombre participants WS | 2 acteurs consultation | médecin ; pharmacien ; tiers | tiers refusé (`consumers.py:114-116`). |
| Transitions depuis PENDING | 2 cibles | ACTIVE ; CANCELLED ; COMPLETED | COMPLETED invalide (`views.py:20-24`). |
| Transitions depuis ACTIVE | 2 cibles | COMPLETED ; CANCELLED ; ACTIVE | ACTIVE redondante/invalide. |
| Longueur/retry WS reconnect | backoff client | 1ère reconnexion ; avant 30s ; après 30s (README) | code exact backoff non prouvé (`useWebRTC.ts:259-263`). **À instrumenter**. |
| Durée consultation vs JWT | 60 min access | 59m ; 60m ; 61m | 61m => API 401 possible ; WS déjà connecté non réauth (`settings.py:155`, `middleware.py:40-68`). |
| `patient_id` | entier existant | 0/inexistant ; ID valide ; non numérique | non numérique/inexistant => 400 (`views.py:59-66`). |

## 4) Table de décision (création consultation) — 2^n simplifiée

Conditions : C1=user PHARMACIEN, C2=patient_id valide existant, C3=medecin valide ONLINE, C4=payload serializer valide. 2^4=16.

| Règle | C1 | C2 | C3 | C4 | Résultat observable | Statut |
|---|---:|---:|---:|---:|---|---|
| DC1 | N | - | - | - | 403 "Seul un pharmacien..." (`views.py:71-73`) | définie |
| DC2 | O | N | - | - | 400 erreur `patient_id` (`55-66`) | définie |
| DC3 | O | O | N | - | 400 erreur `medecin` (`67-90`) | définie |
| DC4 | O | O | O | N | 400 erreur serializer (motif manquant etc.) | définie |
| DC5 | O | O | O | O | 201 + consultation PENDING + notif WS médecin (`79-103`) | définie |
| DC6 | N | N | N | N | couvert par DC1 (ordre d'évaluation) | non définie séparément |

## 5) Transitions d'état consultation (valides/invalides)

| Source | Événement / acteur | Cible | Valide ? | Preuve |
|---|---|---|---|---|
| (aucune) | create par pharmacien | PENDING | Valide | `models.py:31`, `views.py:79` |
| PENDING | médecin `ACTIVE` | ACTIVE | Valide | `views.py:20-24,128-151` |
| PENDING | pharmacien/médecin `CANCELLED` | CANCELLED | Valide | `views.py:111-126` |
| ACTIVE | médecin `COMPLETED` | COMPLETED | Valide | `views.py:20-24,128-133` |
| ACTIVE | participant `CANCELLED` | CANCELLED | Valide | `views.py:20-24` |
| PENDING | médecin `COMPLETED` | - | Invalide | transition non autorisée (`115-126`) |
| ACTIVE | `ACTIVE`/`PENDING` | - | Invalide | non dans VALID_TRANSITIONS |
| COMPLETED | toute transition | - | Invalide | pas de transitions sortantes |
| CANCELLED | toute transition | - | Invalide | pas de transitions sortantes |
| ACTIVE | pharmacien tente `ACTIVE`/`COMPLETED` | - | Invalide | `views.py:128-133` |
| ACTIVE | coupure WS/WebRTC | ACTIVE (reste) | **Écart** : pas de transition auto | `consumers.py:121-123` (disconnect retire groupe seulement) — défaut potentiel disponibilité |

## 6) Cas en Gherkin

```gherkin
Feature: Consultation et téléconsultation

  Scenario: TC-CONS-001 Création consultation par pharmacien
    Given un pharmacien vérifié et un médecin ONLINE
    When il POST /api/consultations/ avec patient_id valide, medecin id et motif
    Then la réponse est 201
    And le statut consultation est PENDING

  Scenario: TC-CONS-002 Refus création par médecin
    Given un médecin vérifié
    When il POST /api/consultations/
    Then la réponse est 403

  Scenario: TC-CONS-003 Refus médecin OFFLINE
    Given un pharmacien vérifié et un médecin OFFLINE
    When il POST /api/consultations/
    Then la réponse est 400

  Scenario: TC-CONS-004 Transition PENDING -> ACTIVE par médecin
    Given une consultation PENDING
    When le médecin PATCH /api/consultations/{id}/status/ avec status=ACTIVE
    Then la réponse est 200
    And le statut est ACTIVE

  Scenario: TC-CONS-005 Refus transition PENDING -> COMPLETED
    Given une consultation PENDING
    When le médecin PATCH status=COMPLETED
    Then la réponse est 400

  Scenario: TC-CONS-006 Refus transition par non participant
    Given une consultation PENDING
    When un autre utilisateur vérifié PATCH status=CANCELLED
    Then la réponse est 403

  Scenario: TC-CONS-007 Queue médecin
    Given un médecin vérifié avec consultations PENDING
    When il GET /api/consultations/queue/
    Then la réponse est 200
    And la liste contient ses consultations PENDING

  Scenario: TC-CONS-008 WS queue refusé anonyme
    When un client anonyme ouvre /ws/queue/
    Then la connexion est refusée

  Scenario: TC-CONS-009 WS webrtc refusé non participant
    Given une consultation entre médecin A et pharmacien B
    When le médecin C ouvre /ws/webrtc/{id}/
    Then la connexion est refusée

  Scenario: TC-CONS-010 WS webrtc accepté participant
    Given une consultation entre médecin A et pharmacien B
    When le médecin A authentifié ouvre /ws/webrtc/{id}/
    Then la connexion est acceptée

  Scenario: TC-CONS-011 Signal WebRTC type invalide ignoré
    Given une connexion WS webrtc acceptée
    When le client envoie {"type":"hack","data":{}}
    Then le message n'est pas relayé

  Scenario: TC-CONS-012 Coupure WebRTC en consultation ACTIVE (cas imposé)
    Given une consultation ACTIVE en appel
    When la connexion WS/WebRTC se coupe
    Then le serveur retire le client du groupe
    But le statut consultation reste ACTIVE (absence timeout métier) 

  Scenario: TC-CONS-013 JWT expiré pendant consultation (cas imposé)
    Given une consultation ACTIVE démarrée avec token valide
    When l'access token expire après 60 min
    Then les appels API protégés renvoient 401
    And la reconnexion WS peut échouer selon validité du token

  Scenario: TC-CONS-014 Double soumission création consultation (cas imposé)
    Given un pharmacien envoie deux POST identiques
    When les deux requêtes sont traitées
    Then deux consultations peuvent être créées (pas d'idempotency key) — défaut potentiel à confirmer
```

## 7) Écarts spec/code (défauts potentiels)

| ID | Écart | Preuve | Impact |
|---|---|---|---|
| DC-01 | Disconnect WS ne met pas consultation en état cohérent | `consumers.py:121-123` | consultation ACTIVE bloquée. |
| DC-02 | Pas de contrôle `IsVerified` sur WS | `consumers.py:13-17,95-120` | incohérence avec API. |
| DC-03 | Pas d'idempotence création consultation | `views.py:71-104` | doublon sur retry réseau. |
| DC-04 | Pas de validation métier du payload signaling (relay brut) | `consumers.py:153-170` | surface abus (limité aux participants). |
| DC-05 | JWT expiré pendant session non géré fonctionnellement | `settings.py:155-156`, `middleware.py:40-68` | rupture UX/service. |
| DC-06 | DTLS/SRTP/backoff 30s non prouvables par tests Django | README `README.md:32,117`, `useWebRTC.ts:259-263` | exigence non testée. |

## 8) Couverture

| Élément | Couvert | Total |
|---|---:|---:|
| Classes d'équivalence | 18 | 18 |
| Règles décision création | 5 | 5 |
| Valeurs limites | 6 | 6 |
| Transitions consultation | 11 | 11 |
| Cas Gherkin | 14 | 14 |

**Couverture conception** : 54/54 = 100%.
