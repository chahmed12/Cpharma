# 05 - Conception des cas de test — Signature et vérification d'ordonnance

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Fonctionnalité : **Signature + vérification d'ordonnance (PKI/RSA-PSS, hash PDF, contrôle d'accès)**
- Périmètre code lu (contraintes réelles) : `backend/apps/prescriptions/models.py:4-38`, `backend/apps/prescriptions/serializers.py:4-33`, `backend/apps/prescriptions/views.py:25-291`, `backend/apps/prescriptions/urls.py:8-16`, `backend/apps/core/permissions.py:5-16`, `backend/apps/core/services/document_service.py:25-48`, `backend/apps/consultations/models.py:7-46`, `backend/config/urls.py:9`.
- Références exigences/risques : R-009, R-010, R-011, R-021, R-022, R-023 (`tests-plan/01-exigences.md`), anomalies A-004/A-008/A-009/A-011 (`tests-plan/02-revue.md`).

## 1) Données (toutes, y compris internes)

| Donnée | Source | Type / domaine réel | Contrainte réelle (code) |
|---|---|---|---|
| `request.user` authentifié | DRF | User | `IsAuthenticated` requis (`prescriptions/views.py:107`). |
| `request.user.is_verified` / superuser | Permission | bool | `IsVerified` : refus si non authentifié ou (`is_verified` faux ET non superuser) (`core/permissions.py:12-16`). |
| `request.user.role` | User | `MEDECIN`/`PHARMACIEN`/`ADMIN` | Création: rôle doit être `MEDECIN` sinon 403 (`prescriptions/views.py:133-136`). |
| `consultation_id` | request.data | int/ID | Obligatoire ; 400 si absent (`182-186`). Doit exister (`189-195`). |
| `consultation.medecin_id` | DB | FK | Doit égaler `medecin.id` courant sinon 403 (`196-197`). |
| `consultation.status` | DB interne | `PENDING/ACTIVE/COMPLETED/CANCELLED` (`consultations/models.py:7-12`) | Création autorisée seulement si `ACTIVE` ou `COMPLETED` (`prescriptions/views.py:198-204`). |
| Existence prescription pour consultation | DB | OneToOne | Si déjà existante => 400 (`206-210`, modèle `OneToOneField` `prescriptions/models.py:11-15`). |
| `ordonnance_data` | request.data (JSON string ou objet) | dict JSON | JSON invalide => 400 (`views.py:64-72`). Validé par `OrdonnanceDataSerializer` (`views.py:74-80`, `serializers.py:5-11`) : `medicaments` liste non vide obligatoire, `posologie` obligatoire ; `duree_traitement`/`instructions` optionnels. |
| `signature` (base64) | request.data | string | Obligatoire avec `sha256_hash` ; sinon 400 (`140-146`). Décodée base64 pour RSA (`views.py:45`, `170-180`). |
| `client_hash` / `sha256_hash` (hex SHA-256) | request.data | string 64 hex attendu | Obligatoire (`140-146`). Comparé au hash serveur du PDF (`99-104`). Stocké unique (`models.py:22`). |
| `pdf_file` | FILES `pdf` | fichier PDF | Obligatoire (`83-88`). Taille max 10 Mo (`25`, `85-89`). MIME réel détecté par magic bytes doit être `application/pdf` (`90-94`, `document_service.py:25-48`). Hash SHA-256 serveur calculé (`96-98`). |
| Clé publique médecin `doctorprofile.public_key` | DB interne | base64 DER (SubjectPublicKeyInfo) | Profil + clé obligatoires (`153-167`). Utilisée pour vérif RSA-PSS SHA-256 saltLength=32 (`29-57`). |
| `signature` crypto valide | calcul | bool | `verify_rsa_signature` False => 400 "Signature numérique invalide" (`171-180`). Exceptions => 400 message technique (`173-180`). |
| `signer_public_key` snapshot | DB interne | text | Stocké à création = clé publique médecin (`217`). **Non renvoyé par serializer liste** (`serializers.py:16-30`) mais renvoyé par `verify` (`views.py:289`). |
| `is_valid` | DB interne | bool | Mis à `True` à la création réussie (`216`), non modifiable via serializer (`read_only_fields` `serializers.py:32`). |
| `is_dispensed` | DB interne | bool default False (`models.py:34`) | Exposé en lecture (`serializers.py:28`) ; **aucun endpoint de dispensation** trouvé (`views.py` n'a pas d'action dispense). |
| `created_at` | DB interne | datetime | auto (`models.py:35`). |
| Token / authentification requête | cookie `AUTH_COOKIE` ou header | JWT | Cookie + méthode mutante => contrôle Origin/Referer (`core/authentication.py:54-69`) ; header Bearer possible (`51-52`). Token invalide/expiré => `None` (non authentifié) (`71-75`). |
| Expiration token JWT | config | durée | Access 60 min / Refresh 7 jours (`config/settings.py:155-156`). **Impact consultation longue non spécifié**. |
| `hash` (verify endpoint) | URL | string | Lookup `sha256_hash=hash` (`views.py:255`). |
| Autorisation verify | DB/rôle | acteur ou admin | Accès si superuser ou ADMIN ou medecin/pharmacien de la consultation (`262-274`) ; sinon 403. |

## 2) Classes d'équivalence (valides / invalides)

| ID | Donnée | Classe valide | Classes invalides |
|---|---|---|---|
| CE-AUTH | Authentification | A1: JWT valide (cookie/header) | A2: absent/expiré/invalide ; A3: cookie mutante + Origin non fiable ; A4: cookie mutante + Origin/Referer absent hors DEBUG/TESTING |
| CE-VER | Compte vérifié | V1: `is_verified=True` ou superuser | V2: authentifié mais non vérifié |
| CE-ROLE | Rôle créateur | R1: `MEDECIN` | R2: `PHARMACIEN` ; R3: `ADMIN` (rôle) ; R4: autre/non prévu |
| CE-CID | `consultation_id` | C1: ID existant | C2: absent ; C3: inexistant ; C4: non entier/malformé (comportement à observer) |
| CE-OWNER | Propriété consultation | O1: consultation.medecin == user | O2: consultation.medecin != user |
| CE-CSTAT | État consultation | S1: `ACTIVE` ; S2: `COMPLETED` | S3: `PENDING` ; S4: `CANCELLED` ; S5: autre futur état |
| CE-DUP | Doublon prescription | D1: aucune prescription pour consultation | D2: prescription déjà existante (OneToOne) |
| CE-ODATA | `ordonnance_data` | J1: JSON valide conforme (`medicaments` liste non vide, `posologie` présent) | J2: JSON invalide ; J3: champs requis manquants ; J4: `medicaments` vide |
| CE-SIG | Signature/hash fournis | G1: `signature` et `client_hash` présents | G2: signature absente ; G3: hash absent ; G4: les deux absents |
| CE-PDF | PDF | P1: PDF présent, <=10Mo, MIME réel `application/pdf`, hash correspond | P2: absent ; P3: >10Mo ; P4: type réel non PDF (HTML/SVG/image) ; P5: hash client != hash serveur |
| CE-KEY | Clé publique médecin | K1: profil existe + `public_key` valide | K2: pas de profil docteur ; K3: `public_key` vide ; K4: clé malformée |
| CE-CRYPTO | Vérification RSA-PSS | X1: signature valide pour payload canonique | X2: signature invalide ; X3: payload altéré ; X4: signature base64 invalide/malformée |
| CE-VHASH | Hash verify | H1: hash existant | H2: hash inexistant |
| CE-VROLE | Acteur verify | L1: médecin consultation ; L2: pharmacien consultation ; L3: admin/superuser | L4: utilisateur authentifié vérifié mais tiers |
| CE-EXP | Expiration ordonnance | E1: non expirée (règle métier) | E2: expirée — **INTROUVABLE dans code** (`prescriptions/models.py:4-38` pas de champ) => **défaut potentiel/spec manquante** |

## 3) Valeurs limites (3 valeurs)

| Donnée | Limite | 3 valeurs | Attendu / preuve |
|---|---|---|---|
| Taille PDF | 10 Mo (`views.py:25`) | 10*1024*1024-1 (valide) ; 10*1024*1024 (valide, `>` strict) ; 10*1024*1024+1 (invalide) | `if pdf_file.size > MAX_PDF_SIZE` (`85-89`). |
| `ordonnance_data.medicaments` | liste non vide (`serializers.py:6-8`) | 0 élément (invalide) ; 1 élément (valide) ; N>1 (valide) | `allow_empty=False`. |
| Longueur `sha256_hash` | 64 hex attendu / champ max 512 (`models.py:22`) | 63 chars (format invalide, à tester) ; 64 chars (valide) ; 65 chars (invalide) | **Limite format non validée explicitement côté API** ; champ DB 512. Défaut potentiel de validation. |
| `signature` | présence | vide `""` ; base64 invalide ; base64 valide/signature cryptographiquement invalide | `not signature or not client_hash` rejette vide (`140-146`) ; base64/padding invalide => 400 (`173-180`). |
| Nb prescriptions par consultation | 0/1 | 0 (création OK) ; 1 (rejet 400) ; 2 (impossible via OneToOne+check) | `views.py:206-210`, `models.py:11-15`. |
| JWT access token | 60 min (`config/settings.py:155`) | juste avant exp (valide) ; à expiration (invalide) ; après exp (invalide) | `SimpleJWT` + `get_validated_token` (`authentication.py:71-75`). |
| Tentatives / double soumission | 1 requête | 1ère (201) ; 2e identique (400 doublon) ; 2e parallèle (race possible) | **Idempotence retry non spécifiée** (A-008). |

## 4) Table de décision (création ordonnance) — 2^n, classification, simplification

Conditions retenues (pertinentes, combinables) : C1=authentifié+vérifié, C2=rôle MEDECIN, C3=consultation existe+appartient au médecin, C4=statut consultation ACTIVE/COMPLETED, C5=pas de doublon, C6=payload+PDF+hash+signature présents et format valides, C7=signature RSA valide + hash PDF correspond.

Colonnes théoriques : 2^7 = 128. Classification (par classe, une invalide dominante par cas) :

| Règle | C1 | C2 | C3 | C4 | C5 | C6 | C7 | Classe | Résultat attendu (observable) | Statut |
|---|---|---|---|---|---|---|---|---|---|---|
| DT1 | N | - | - | - | - | - | - | définie | 401 Unauthorized (pas d'auth) ou 403 (non vérifié) via permissions (`views.py:107`, `core/permissions.py:12-16`) | définie |
| DT2 | O | N | - | - | - | - | - | définie | 403 "Seul le médecin peut créer une ordonnance..." (`views.py:133-136`) | définie |
| DT3 | O | O | N | - | - | - | - | définie | 400 "consultation_id requis" / 404 "Consultation introuvable." / 403 "...non autorisé..." (`182-197`) | définie |
| DT4 | O | O | O | N | - | - | - | définie | 400 "L'ordonnance ne peut être créée que pour une consultation ACTIVE ou TERMINÉE." (`198-204`) | définie |
| DT5 | O | O | O | O | N | - | - | définie | 400 "Une ordonnance existe déjà pour cette consultation." (`206-210`) | définie |
| DT6 | O | O | O | O | O | N | - | définie | 400 erreur payload (JSON/signature/hash/PDF/MIME/taille/hash mismatch) (`64-104,140-167`) | définie |
| DT7 | O | O | O | O | O | O | N | définie | 400 "Signature numérique invalide ou non conforme." ou 400 erreur technique (`171-180`) | définie |
| DT8 | O | O | O | O | O | O | O | définie | 201 + prescription créée, `is_valid=True`, `signer_public_key` snapshot, audit, notification (`212-239`) | définie |
| DT9 | O | O | O | O | O | O | O mais ordonnance expirée | définie (métier) | **INTROUVABLE** : aucun contrôle d'expiration. Comportement actuel = 201 si signature valide. **Défaut potentiel / exigence manquante (R-021, A-009)** | définie |
| DT10 | - | - | - | - | - | - | - | impossible | C7=O avec C6=N impossible (signature vérifiable suppose payload/hash/PDF/signature présents) | impossible |
| DT11 | O | N | O | O | O | O | O | non définie explicitement | Rôle non MEDECIN devrait être refusé avant contrôles métier (ordre réel conforme : rôle vérifié tôt) (`133-136`) | non définie (couvert par DT2) |

**Simplification** : 128 -> 9 règles utiles (DT1-DT9) + classes impossibles regroupées. Justification : priorité aux garde-fous (auth/role/propriété/état/doublon/format/crypto) en évaluation séquentielle comme dans le code (`views.py:133-240`).

## 5) Transitions d'état de l'ordonnance (avec invalides)

État observé dans le modèle (pas de machine d'état explicite) : `backend/apps/prescriptions/models.py:23-35`.
- `is_valid` : bool (positionné à la création ; pas de transition exposée).
- `is_dispensed` : bool default False.
- Pas de `status`, pas d'`expires_at/valid_until`, pas d'annulation.

| État source (reconstruit) | Événement | État cible | Valide ? | Preuve / écart |
|---|---|---|---|---|
| (inexistante) | Création signature+PDF+hash valides, consultation ACTIVE/COMPLETED, acteur médecin autorisé | Existe, `is_valid=True`, `is_dispensed=False` | Valide | `views.py:212-217` |
| (inexistante) | Création avec signature/hash invalide | (inexistante) | Valide (rejet) | `views.py:170-180,99-104` |
| Existe, `is_valid=True`, `is_dispensed=False` | 2e création même consultation | Même état (rejet) | Invalide / bloqué | `views.py:206-210`, OneToOne `models.py:11-15` |
| Existe, `is_valid=True`, `is_dispensed=False` | Vérification par acteur | Même état (lecture) | Valide | `views.py:242-291` |
| Existe, `is_valid=True`, `is_dispensed=False` | Dispensation | `is_dispensed=True` | **INTROUVABLE côté API** (action absente) | `models.py:34` champ présent, `core/models.py:28` action audit existe, pas d'endpoint dans `views.py` |
| Existe, `is_valid=True`, `is_dispensed=True` | Re-dispensation | `is_dispensed=True` | **INTROUVABLE** (pas d'endpoint) | défaut potentiel A-004 |
| Existe, `is_valid=True`, *`is_dispensed=False` | Expiration temporelle | Expirée | **INTROUVABLE** (pas de champ/état) | défaut potentiel R-021/A-009 |
| Existe, `is_valid=False` | Création normale | N/A | Impossible par code actuel (création met `is_valid=True`) | `views.py:216` |
| Toute existante | Modification signature/hash/ordonnance_data | Altérée | Invalide (pas d'endpoint update exposé en écriture métier ; serializer read-only partiel) | `serializers.py:32` read_only ; ViewSet est ModelViewSet mais usage métier prévu POST/GET/verify (`urls.py:12-16`) — **à confirmer** |

## 6) Cas en Gherkin (une seule classe invalide par cas)

```gherkin
Feature: Signature et vérification d'ordonnance

  Background:
    Given un médecin vérifié avec un profil et une clé publique valide
    And un pharmacien vérifié
    And une consultation ACTIVE entre ce pharmacien et ce médecin

  # Nominal
  Scenario: TC-PRES-001 Création valide d'ordonnance signée
    Given le médecin est authentifié avec un token valide
    And "consultation_id" référence la consultation ACTIVE du médecin
    And "ordonnance_data" est un JSON valide avec medicaments non vide et posologie
    And "signature" est une signature RSA-PSS base64 valide du payload canonique
    And "sha256_hash" correspond au SHA-256 du PDF fourni
    And le fichier "pdf" est un PDF réel de taille <= 10 Mo
    When le médecin POST /api/prescriptions/
    Then la réponse est 201
    And le corps contient is_valid=true et sha256_hash
    And une Prescription est persistée avec signer_public_key non vide

  # Auth / permission (une classe invalide: non authentifié)
  Scenario: TC-PRES-002 Refus création sans authentification
    Given aucune authentification
    When un client POST /api/prescriptions/ avec un payload par ailleurs valide
    Then la réponse est 401

  # Permission (une classe invalide: non vérifié)
  Scenario: TC-PRES-003 Refus création utilisateur non vérifié
    Given un médecin authentifié mais is_verified=false
    When il POST /api/prescriptions/ avec un payload par ailleurs valide
    Then la réponse est 403

  # Rôle (une classe invalide: pharmacien)
  Scenario: TC-PRES-004 Refus création par pharmacien
    Given le pharmacien est authentifié et vérifié
    When il POST /api/prescriptions/ pour une consultation ACTIVE
    Then la réponse est 403
    And le message indique que seul le médecin peut créer une ordonnance

  # Propriété (une classe invalide: consultation d'un autre médecin)
  Scenario: TC-PRES-005 Refus création pour consultation d'un autre médecin
    Given un autre médecin authentifié et vérifié
    When il POST /api/prescriptions/ avec consultation_id appartenant au premier médecin
    Then la réponse est 403

  # État consultation (une classe invalide: PENDING)
  Scenario: TC-PRES-006 Refus création si consultation PENDING
    Given la consultation est en statut PENDING
    When le médecin propriétaire POST /api/prescriptions/ avec payload valide
    Then la réponse est 400
    And le message indique ACTIVE ou TERMINÉE

  # Doublon (une classe invalide: prescription existante)
  Scenario: TC-PRES-007 Refus doublon de prescription
    Given une prescription valide existe déjà pour la consultation
    When le médecin POST /api/prescriptions/ à nouveau pour la même consultation
    Then la réponse est 400
    And le message indique qu'une ordonnance existe déjà

  # Données manquantes (une classe invalide: signature absente)
  Scenario: TC-PRES-008 Refus sans signature
    Given le médecin est authentifié et propriétaire de la consultation ACTIVE
    When il POST /api/prescriptions/ sans champ "signature" mais avec hash et PDF valides
    Then la réponse est 400

  # PDF (une classe invalide: hash mismatch)
  Scenario: TC-PRES-009 Refus si hash PDF ne correspond pas
    Given le médecin est authentifié et propriétaire
    When il POST /api/prescriptions/ avec un sha256_hash différent du PDF envoyé
    Then la réponse est 400
    And le message indique hash non concordant

  # PDF (une classe invalide: taille > 10Mo)
  Scenario: TC-PRES-010 Refus si PDF dépasse 10 Mo
    Given le médecin est authentifié et propriétaire
    When il POST /api/prescriptions/ avec un PDF de 10*1024*1024+1 octets
    Then la réponse est 400

  # Crypto (une classe invalide: signature invalide)
  Scenario: TC-PRES-011 Refus si signature RSA-PSS invalide
    Given le médecin est authentifié et propriétaire
    When il POST /api/prescriptions/ avec une signature base64 ne correspondant pas au payload
    Then la réponse est 400
    And le message indique signature numérique invalide

  # Verify nominal acteur
  Scenario: TC-PRES-012 Vérification par pharmacien acteur
    Given une prescription existante pour la consultation
    And le pharmacien acteur est authentifié et vérifié
    When il GET /api/prescriptions/verify/{sha256_hash}/
    Then la réponse est 200
    And le corps contient ordonnance_data, signature, sha256_hash, is_valid, medecin_public_key

  # Verify (une classe invalide: tiers)
  Scenario: TC-PRES-013 Refus vérification par tiers non acteur
    Given une prescription existante
    And un autre utilisateur vérifié non acteur est authentifié
    When il GET /api/prescriptions/verify/{sha256_hash}/
    Then la réponse est 403

  # Cas imposé: double signature/soumission
  Scenario: TC-PRES-014 Double soumission création ordonnance
    Given une consultation ACTIVE sans ordonnance
    When le médecin soumet deux fois la même requête POST valide
    Then la première réponse est 201
    And la seconde réponse est 400
    And une seule Prescription existe en base

  # Cas imposé: ordonnance expirée
  Scenario: TC-PRES-015 Ordonnance expirée (exigence manquante)
    Given une prescription valide créée il y a une durée supérieure à la validité légale
    When un pharmacien acteur GET /api/prescriptions/verify/{sha256_hash}/
    Then le comportement attendu doit être défini (refus ou avertissement)
    But le code actuel ne contrôle aucune date d'expiration
```

## 7) Écarts spécification / code (défauts potentiels)

| ID | Écart | Preuve spec/code | Impact |
|---|---|---|---|
| DP-01 | Pas d'expiration d'ordonnance | R-021/A-009 ; `prescriptions/models.py:4-38` sans `expires_at` ; `views.py:242-287` sans contrôle date | Ordonnance ancienne utilisable. |
| DP-02 | Dispensation annoncée mais endpoint absent | README `README.md:54` ; `is_dispensed` (`models.py:34`) ; action audit `PRESCRIPTION_DISPENSED` (`core/models.py:28`) ; aucune action dispense dans `prescriptions/views.py` | Sur-délivrance non maîtrisable via API. |
| DP-03 | Idempotence réseau non explicite | `views.py:206-210` bloque doublon DB ; pas d'idempotency key | Double clic/retry => erreurs 400 après succès possible côté client. |
| DP-04 | Format `sha256_hash` non validé strictement (64 hex) | `views.py:140-146` teste présence seulement ; `models.py:22` max_length=512 | Valeurs non conformes potentiellement stockées/rejetées tard. |
| DP-05 | `verify` ne revalide pas la signature cryptographique | `views.py:283-291` renvoie `is_valid` stocké + signature + clé ; pas de recalcul RSA-PSS | Détection dépend de l'intégrité en base (à confirmer comme choix). |
| DP-06 | Endpoint `list/retrieve` ModelViewSet exposé par défaut | `views.py:105` hérite `ModelViewSet` ; URLs router (`urls.py:8-10`) exposent routes standard ; besoin de confirmer exposition voulue | Surface d'accès plus large que nécessaire (à évaluer). |
| DP-07 | Logs erreur PKI peuvent exposer détails techniques | `views.py:176-180` renvoie `str(e)` au client | Fuite d'information technique (faible). |

## 8) Couverture

| Élément | Couvert | Total | Détail |
|---|---:|---:|---|
| Classes d'équivalence | 23 | 23 | CE-AUTH/V1-V4, VER, ROLE, CID, OWNER, CSTAT, DUP, ODATA, SIG, PDF, KEY, CRYPTO, VHASH, VROLE, EXP |
| Règles décision (utiles) | 9 | 9 | DT1-DT9 (128 combinaisons théoriques simplifiées) |
| Valeurs limites | 7 | 7 | taille PDF, medicaments vide/1/N, hash 63/64/65, signature vide/invalide, doublon 0/1/2, JWT avant/à/après exp, double soumission |
| Transitions ordonnance | 9 | 9 | dont 4 invalides/impossibles/INTROUVABLEs explicitement tracées |
| Cas Gherkin | 15 | 15 | TC-PRES-001..015 (1 classe invalide dominante par cas négatif) |

**Couverture globale (items conception tracés)** : 63/63 = **100%** (dans le périmètre de cette conception ; pas une preuve d'exécution). Exécution automatisée existante liée : `backend/apps/prescriptions/tests.py` couvre une partie (création, hash, acteur verify) — à confronter au détail des cas.
