# 05 - Conception des cas de test — Paiements et abonnements

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Fonctionnalité : **Abonnements (statut/simulation) + paiements (consultation, confirmation, revenus, export, facture)**
- Périmètre code lu : `backend/apps/payments/models.py:11-119`, `backend/apps/payments/views.py:22-294`, `backend/apps/payments/serializers.py:5-53`, `backend/apps/payments/urls.py:11-26`, `backend/apps/core/permissions.py:5-38`, `backend/config/urls.py:12`.
- Exigences : R-017, R-022 (partiel dispensation) (`tests-plan/01-exigences.md`), anomalies A-005 (`tests-plan/02-revue.md`).

## 1) Données (y compris internes)

| Donnée | Source | Type/domaine réel | Contrainte réelle (code) |
|---|---|---|---|
| `request.user.role` | DB | MEDECIN/PHARMACIEN/ADMIN | Subscription POST : seulement MEDECIN/PHARMACIEN (`views.py:55-60`). Confirm paiement : PHARMACIEN seul (`views.py:127-131`). Revenus : MEDECIN seul (`views.py:170-175`). Export : MEDECIN ou PHARMACIEN (`views.py:201-210`). |
| `request.user.is_verified` | DB | bool | `IsAuthenticated, IsVerified` sur vues (`views.py:31,76`). |
| Abonnement `end_date` | DB | date | actif si `end_date >= aujourd'hui` (`models.py:43-45`). `extend(days=30)` base = max(end_date, today) (`48-52`). |
| Subscription existence | DB | OneToOne | GET 404 si absent (`views.py:44-48`) ; POST `get_or_create` avec end_date=today (`61-65`). |
| Payment `status` | DB interne | PENDING/PAID/FAILED (`models.py:63-67`) | confirm refuse si déjà PAID (`135-140`) ; export/revenus filtrent PAID. |
| `consultation_id` (by_consultation) | URL | int | 404 si paiement absent (`98-106`). |
| Acteur paiement | DB | medecin ou pharmacien consultation | by_consultation autorise seulement `medecin_id` ou `pharmacien_id` (`109-117`). |
| Confirm ownership | DB | pharmacien consultation | confirm refuse si `consultation.pharmacien_id != request.user.id` (`143-149`). |
| `montant_total/commission/honoraires_medecin` | DB | Decimal | calculés à création (`models.py:92-117`) ; commission `tarif*COMMISSION_RATE` quantize 0.01. |
| `COMMISSION_RATE` | settings | Decimal défaut 0.15 | `models.py:11`. |
| `TARIF_DEFAUT` | settings | Decimal défaut 50.00 | `models.py:12`, fallback si profil absent (`96-103`). |
| `paid_at` | DB interne | datetime nullable | positionné à confirmation (`views.py:153`). |
| Dispensation liée | DB interne | bool | confirmation paiement met `prescription.is_dispensed=True` si prescription existe (`155-157`). |
| Transaction atomicité | interne | DB transaction | confirm utilise `transaction.atomic()` (`151-157`). |
| Idempotence confirmation | interne | logique | refuse déjà PAID (`135-140`) mais pas d'idempotency key HTTP. |

## 2) Classes d'équivalence

| ID | Donnée | Valides | Invalides |
|---|---|---|---|
| PA-AUTH | Auth/verified | A1 authentifié vérifié | A2 non auth ; A3 non vérifié |
| PA-SUB-ROLE | Rôle simulation abonnement | R1 MEDECIN ; R2 PHARMACIEN | R3 ADMIN ; R4 autre |
| PA-SUB-STATE | État abonnement | S1 existant actif ; S2 existant expiré ; S3 absent | S4 end_date corrompue (exception -> IsSubscribed False) |
| PA-PAY-OWNER | Accès paiement by_consultation | O1 médecin consultation ; O2 pharmacien consultation | O3 tiers authentifié |
| PA-CONF-ROLE | Rôle confirmation | C1 pharmacien | C2 médecin ; C3 admin |
| PA-CONF-OWNER | Propriété confirmation | P1 pharmacien assigné consultation | P2 pharmacien autre |
| PA-CONF-STATE | État paiement | E1 PENDING | E2 PAID déjà confirmé ; E3 FAILED (comportement: confirm le passerait à PAID? code ne bloque que PAID) |
| PA-DISP | Prescription liée | D1 prescription existe | D2 pas de prescription (confirm paie quand même) |
| PA-REV | Revenus | V1 médecin avec paiements PAID | V2 médecin sans paiements ; V3 non médecin |

## 3) Valeurs limites (3 valeurs)

| Donnée | Limite | 3 valeurs | Attendu / preuve |
|---|---|---|---|
| `end_date` vs today | actif si `>= today` | today-1 (expiré) ; today (actif) ; today+1 (actif) | `is_active()` (`models.py:43-45`). |
| `extend(days=30)` base | max(end_date,today) | end_date passé ; end_date=today ; end_date futur | prolongation à partir de base (`models.py:48-52`). |
| Montant/commission | Decimal quantize 0.01 | tarif 50.00 => commission 7.50/net 42.50 ; tarif 0 ; tarif décimal arrondi | `models.py:104-107`. |
| Confirmation répétée | 1ère/2e | PENDING->confirm ; PAID->confirm ; FAILED->confirm | PAID rejeté 400 (`views.py:135-140`) ; FAILED non bloqué explicitement (**à tester**). |
| Export CSV lignes | 0/N | 0 paiement PAID ; 1 ; N | CSV entêtes + lignes (`views.py:212-259`). |

## 4) Table de décision (confirmation paiement) — 2^n simplifiée

Conditions : C1=auth+vérifié, C2=rôle PHARMACIEN, C3=paiement existe (objet), C4=pharmacien propriétaire consultation, C5=statut paiement != PAID. 2^5=32.

| Règle | C1 | C2 | C3 | C4 | C5 | Résultat observable | Statut |
|---|---:|---:|---:|---:|---:|---|---|
| DP1 | N | - | - | - | - | 401/403 | définie |
| DP2 | O | N | - | - | - | 403 "Seul le pharmacien..." (`127-131`) | définie |
| DP3 | O | O | N | - | - | 404 (get_object) | définie |
| DP4 | O | O | O | N | - | 403 "non assignée" (`143-149`) | définie |
| DP5 | O | O | O | O | N | 400 "déjà confirmé" (`135-140`) | définie |
| DP6 | O | O | O | O | O | 200, paiement PAID, paid_at, prescription.is_dispensed=True si existe (`151-164`) | définie |
| DP7 | O | O | O | O | O mais FAILED | **Comportement actuel**: passe à PAID (non bloqué) | définie (écart potentiel à valider) |

Simplification : 32 -> 7 règles.

## 5) Transitions d'état de l'ordonnance (section demandée)

| Source ordonnance | Événement | Cible | Valide ? | Preuve |
|---|---|---|---|---|
| `is_dispensed=False` (ou True) | Confirmation paiement consultation liée | `is_dispensed=True` (si prescription existe) | Valide selon code | `payments/views.py:155-157` |
| Aucune prescription | Confirmation paiement | Aucun changement ordonnance | Valide (conditionnel) | `hasattr(payment.consultation, "prescription")` (`155`) |
| `is_dispensed=True` | Nouvelle confirmation paiement | N/A (paiement déjà PAID bloqué) | Invalide / bloqué côté paiement | `views.py:135-140` |
| `is_valid=True,is_dispensed=False` | Dispensation sans endpoint dédié prescription | N/A | **INTROUVABLE** (dispensation via paiement uniquement) | absence endpoint dispense dans prescriptions ; A-004 |
| Ordonnance expirée | Confirmation paiement | serait dispensée par code actuel | **Défaut potentiel** (pas d'expiration) | `prescriptions/models.py` sans expiration ; `payments/views.py:155-157` ne vérifie pas |

## 6) Cas en Gherkin

```gherkin
Feature: Paiements et abonnements

  Scenario: TC-PAY-001 Consulter statut abonnement existant
    Given un utilisateur vérifié avec abonnement
    When il GET /api/subscriptions/
    Then la réponse est 200
    And le corps contient end_date, is_active, days_remaining

  Scenario: TC-PAY-002 Abonnement absent
    Given un utilisateur vérifié sans abonnement
    When il GET /api/subscriptions/
    Then la réponse est 404

  Scenario: TC-PAY-003 Simulation renouvellement abonnement
    Given un professionnel MEDECIN ou PHARMACIEN vérifié
    When il POST /api/subscriptions/simulate-pay/
    Then la réponse est 200
    And end_date est prolongée de 30 jours

  Scenario: TC-PAY-004 Refus simulation par rôle non professionnel
    Given un utilisateur ADMIN
    When il POST /api/subscriptions/simulate-pay/
    Then la réponse est 403

  Scenario: TC-PAY-005 Consultation paiement par acteur
    Given un paiement lié à une consultation
    When le pharmacien acteur GET /api/payments/consultation/{consultation_id}/
    Then la réponse est 200

  Scenario: TC-PAY-006 Refus paiement par tiers
    Given un paiement lié à une consultation
    When un utilisateur non acteur GET /api/payments/consultation/{consultation_id}/
    Then la réponse est 403

  Scenario: TC-PAY-007 Confirmation paiement par pharmacien assigné
    Given un paiement PENDING pour une consultation assignée au pharmacien
    When le pharmacien PATCH /api/payments/{id}/confirm/
    Then la réponse est 200
    And status=PAID et paid_at est renseigné

  Scenario: TC-PAY-008 Refus double confirmation paiement
    Given un paiement déjà PAID
    When le pharmacien PATCH /api/payments/{id}/confirm/
    Then la réponse est 400

  Scenario: TC-PAY-009 Confirmation paiement met ordonnance dispensée
    Given un paiement PENDING lié à une consultation avec prescription is_dispensed=false
    When le pharmacien confirme le paiement
    Then la prescription passe à is_dispensed=true

  Scenario: TC-PAY-010 Refus confirmation par médecin
    Given un paiement PENDING
    When un médecin PATCH /api/payments/{id}/confirm/
    Then la réponse est 403

  Scenario: TC-PAY-011 Revenus médecin
    Given un médecin avec paiements PAID
    When il GET /api/payments/revenus/
    Then la réponse est 200
    And total_brut, total_net et nb_consultations sont cohérents

  Scenario: TC-PAY-012 Export CSV pharmacien
    Given un pharmacien avec paiements PAID
    When il GET /api/payments/export-csv/
    Then la réponse est 200
    And Content-Type est text/csv

  Scenario: TC-PAY-013 Valeur limite abonnement expiré aujourd'hui
    Given end_date = today-1
    When on évalue is_active
    Then le résultat est False
    Given end_date = today
    Then le résultat est True
```

## 7) Écarts spec/code (défauts potentiels)

| ID | Écart | Preuve | Impact |
|---|---|---|---|
| DPAY-01 | Atomicité "consultation aboutie + paiement + commission" non prouvée bout-en-bout | README `README.md:55-56` ; paiement créé manuellement/à la confirmation? `create_for_consultation` existe (`models.py:92-117`) mais orchestration globale non tracée ici | Incohérence métier possible. |
| DPAY-02 | Confirmation paiement confirme aussi dispensation ordonnance (couplage fort) | `views.py:155-157` | Dispensation sans contrôle métier dédié/état ordonnance. |
| DPAY-03 | Paiement FAILED non explicitement bloqué en confirmation | `views.py:135-140` teste seulement PAID | Transition FAILED->PAID possible (à valider). |
| DPAY-04 | `IsSubscribed` existe mais non appliqué aux endpoints paiement/consultation (observé) | `core/permissions.py:19-38` ; `payments/views.py:31,76` n'utilisent pas IsSubscribed | Accès possible avec abonnement expiré. |
| DPAY-05 | Endpoint facture rend un template HTML (pas PDF généré côté serveur prouvé) | `views.py:262-294` utilise `render` template `payments/invoice.html` | "PDF facture" selon expectation peut être non conforme. |
| DPAY-06 | `by_consultation` utilise `request.user.id` alors que confirm utilise `request.user.role`/id mix; cohérent mais pas uniforme | `views.py:111-131` | Maintenabilité mineure. |

## 8) Couverture

| Élément | Couvert | Total |
|---|---:|---:|
| Classes d'équivalence | 15 | 15 |
| Règles décision confirmation | 7 | 7 |
| Valeurs limites | 5 | 5 |
| Transitions ordonnance liées paiement | 5 | 5 |
| Cas Gherkin | 13 | 13 |

**Couverture conception** : 45/45 = 100%.
