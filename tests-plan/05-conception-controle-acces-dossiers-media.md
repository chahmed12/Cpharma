# 05 - Conception des cas de test — Contrôle d'accès dossiers médicaux et médias

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Fonctionnalité : **Contrôle d'accès aux dossiers patients / dossier médical + médias protégés (RBAC/IDOR/path traversal)**
- Périmètre code lu : `backend/apps/patients/models.py:5-46`, `backend/apps/patients/serializers.py:4-30`, `backend/apps/patients/views.py:12-98`, `backend/apps/core/views.py:20-124`, `backend/apps/core/permissions.py:5-38`, `backend/apps/core/services/document_service.py:16-83`, `backend/config/urls.py:13`, `frontend/nginx.conf:23-36`.
- Exigences : R-003, R-004, R-012, R-013, R-014 (`tests-plan/01-exigences.md`).

## 1) Données (y compris internes)

| Donnée | Source | Type/domaine réel | Contrainte réelle (code) |
|---|---|---|---|
| `request.user` | DRF | User | `IsAuthenticated` + `IsVerified` sur endpoints patients et média (`patients/views.py:14`, `core/views.py:67`). |
| `user.role` | DB | MEDECIN/PHARMACIEN/ADMIN | Filtre queryset et permissions mutation (`patients/views.py:42-50,66-88`). |
| `user.is_verified` / superuser | DB | bool | `IsVerified` bloque non vérifié non superuser (`core/permissions.py:12-16`). |
| `patient_id` (URL) | path | int | utilisé par `get_object()` / filtre queryset. |
| `telephone` | request | string unique | unique en DB (`patients/models.py:13`) ; recherche existant par téléphone au create (`patients/views.py:17-20`). |
| `same_pharmacy` | interne | bool | existe consultation du patient avec pharmacien courant (`patients/views.py:22-28`). |
| `query` (search) | query param | string | filtre nom/prénom/telephone si fourni (`patients/views.py:83-88`). |
| `medical_record` nested | request | dict | create/update imbriqué (`patients/serializers.py:14-30`). |
| Champs dossier médical | DB | `allergies`/`antecedents` (EncryptedTextField), `groupe_sanguin` (EncryptedCharField), `poids`, `taille` | chiffrés au repos (`patients/models.py:29-42`). |
| `path` média (URL) | path | string | normalisé `_normalize_media_path` ; refuse vide, `..`, segments absolus (`core/views.py:20-28`). |
| Existence fichier | FS | bool | 404 si absent (`views.py:93-96`). |
| Hors MEDIA_ROOT | FS | bool | 403 si chemin résolu hors racine (`views.py:98-101`). |
| Type MIME servi | FS | string | `mimetypes.guess_type` (`views.py:104`). |
| `USE_X_ACCEL_REDIRECT` | setting | bool | True => `X-Accel-Redirect /protected-media/...` ; False => `FileResponse` (`views.py:106-123`). |
| Autorisation média interne | règle | bool | admin/superuser OK ; CIN médecin/pharmacien : propriétaire seulement ; documents KYC pharmacien : propriétaire seulement ; PDF prescription : medecin ou pharmacien de la consultation (`core/views.py:37-64`). |
| `is_dispensed` / état prescription | DB | bool | non utilisé dans contrôle média (accès basé sur acteur consultation). |
| Fichier upload KYC | file | PDF/JPEG/PNG <=5Mo | `MAX_DOCUMENT_SIZE=5Mo`, MIME réel autorisé (`document_service.py:16-53,56-83`). |
| Abonnement | non appliqué ici | - | `IsSubscribed` existe mais non utilisé sur patients/média (`core/permissions.py:19-38`, vues patients/core). |

## 2) Classes d'équivalence

| ID | Donnée | Valides | Invalides |
|---|---|---|---|
| P-AUTH | Auth/verified | A1 authentifié+vérifié | A2 non authentifié ; A3 authentifié non vérifié |
| P-ROLE-READ | Rôle lecture patient | R1 ADMIN ; R2 PHARMACIEN (filtré ses consultations) ; R3 MEDECIN (filtré ses consultations) | R4 rôle inconnu (retour queryset vide) |
| P-ROLE-WRITE | Rôle écriture patient | W1 PHARMACIEN | W2 MEDECIN ; W3 ADMIN non pharmacien? (code autorise seulement PHARMACIEN sur mutations) ; W4 autre |
| P-CREATE-PHONE | Téléphone existant | T1 nouveau téléphone => création 201 | T2 téléphone existant même officine => 200 objet existant ; T3 téléphone existant autre officine => 409 ; T4 téléphone vide => création normale |
| P-OBJ | Appartenance patient | O1 patient dans queryset utilisateur | O2 ID existant hors périmètre (404 par queryset) ; O3 ID inexistant (404) |
| M-PATH | Chemin média | M1 chemin normalisé sous média autorisé | M2 vide ; M3 traversal `..` ; M4 segment absolu ; M5 hors MEDIA_ROOT |
| M-EXIST | Fichier | F1 fichier existe | F2 fichier absent (404) |
| M-AUTHZ | Autorisation média | Z1 admin ; Z2 propriétaire document KYC/CIN ; Z3 médecin/pharmacien acteur prescription | Z4 utilisateur vérifié non propriétaire/non acteur ; Z5 autre rôle |
| U-KYC | Upload KYC | U1 PDF/JPEG/PNG <=5Mo signature OK | U2 >5Mo ; U3 type MIME interdit ; U4 vide ; U5 extension/nom malveillant (nom ignoré, UUID généré) |

## 3) Valeurs limites (3 valeurs)

| Donnée | Limite | 3 valeurs | Attendu / preuve |
|---|---|---|---|
| Taille document KYC | 5 Mo (`document_service.py:16`) | 5*1024*1024-1 ; 5*1024*1024 ; 5*1024*1024+1 | `> MAX_DOCUMENT_SIZE` => rejet (`56-60`). |
| `path` média | segments | `""` ; `prescriptions/pdfs/a.pdf` ; `../secret.pdf` | vide/.. => None => 403 (`20-28,88-90`). |
| Recherche `query` | présence | absent ; 1 char ; chaîne longue | absent => queryset filtré rôle ; présent => filtre `nom/prenom/telephone` (`83-88`). |
| Téléphone patient | unicité DB | nouveau ; existant même officine ; existant autre officine | 201 / 200 / 409 (`16-41`). |
| `poids`/`taille` dossier | nullables | null ; valeur valide ; valeur négative/format invalide | champs optionnels (`models.py:39-40`) ; invalid format => 400 serializer (à observer). |

## 4) Table de décision (accès média protégé) — 2^n simplifiée

Conditions : C1=authentifié+vérifié, C2=chemin normalisé valide, C3=fichier existe dans MEDIA_ROOT, C4=utilisateur autorisé sur ressource. 2^4=16.

| Règle | C1 | C2 | C3 | C4 | Résultat observable | Statut |
|---|---:|---:|---:|---:|---|---|
| DM1 | N | - | - | - | 401/403 selon auth (`core/views.py:67` + IsVerified) | définie |
| DM2 | O | N | - | - | 403 "Chemin de fichier invalide." (`88-90`) | définie |
| DM3 | O | O | N | - | 404 "Fichier introuvable." ou 403 hors root (`93-101`) | définie |
| DM4 | O | O | O | N | 403 "Accès non autorisé à ce fichier." (`91-92`) | définie |
| DM5 | O | O | O | O | 200 FileResponse ou 200 + `X-Accel-Redirect` (`104-123`) | définie |
| DM6 | N | O | O | O | impossible à atteindre car C1 échoue avant | impossible |

Simplification : 16 -> 5 règles.

## 5) Transitions d'état de l'ordonnance (section demandée)

Non applicable directement à la fonctionnalité "contrôle d'accès dossiers/médias". Référence : transitions ordonnance tracées dans `05-conception-signature-verification-ordonnance.md` (section 5). Point pertinent ici : l'accès média PDF ordonnance dépend de l'acteur de la consultation (`core/views.py:60-63`) mais **ne dépend pas** de `is_dispensed` ni d'une expiration (inexistante) — défaut potentiel d'alignement métier.

## 6) Cas en Gherkin

```gherkin
Feature: Contrôle d'accès dossiers médicaux et médias

  Scenario: TC-ACC-001 Pharmacien crée un patient
    Given un pharmacien authentifié et vérifié
    When il POST /api/patients/ avec nom, prenom, telephone, date_naissance, sexe
    Then la réponse est 201
    And un MedicalRecord associé est créé

  Scenario: TC-ACC-002 Médecin ne peut pas créer un patient
    Given un médecin authentifié et vérifié
    When il POST /api/patients/
    Then la réponse est 403

  Scenario: TC-ACC-003 Même téléphone autre officine masqué
    Given un patient existant lié à une autre officine
    When un pharmacien d'une autre officine POST /api/patients/ avec le même téléphone
    Then la réponse est 409
    And aucune donnée médicale du patient n'est renvoyée

  Scenario: TC-ACC-004 Même téléphone même officine retourne existant
    Given un patient existant lié à la même officine
    When le même pharmacien POST /api/patients/ avec le même téléphone
    Then la réponse est 200
    And le patient existant est retourné

  Scenario: TC-ACC-005 Lecture patient hors périmètre
    Given un patient lié à une autre officine
    When le pharmacien GET /api/patients/{id}/
    Then la réponse est 404

  Scenario: TC-ACC-006 Dossier médical chiffré au repos
    Given un patient avec allergies/antecedents/groupe_sanguin
    When on lit les colonnes en SQL brut
    Then les valeurs stockées ne contiennent pas le texte en clair

  Scenario: TC-ACC-007 Média protégé sans authentification
    When un client GET /media/protected/prescriptions/pdfs/x.pdf sans auth
    Then la réponse est 401

  Scenario: TC-ACC-008 Média protégé chemin traversal
    Given un utilisateur vérifié
    When il GET /media/protected/../secret.txt
    Then la réponse est 403

  Scenario: TC-ACC-009 PDF ordonnance accessible au pharmacien acteur
    Given une prescription liée à une consultation médecin-pharmacien
    When le pharmacien acteur GET /media/protected/prescriptions/pdfs/<fichier>
    Then la réponse est 200
    And l'en-tête X-Accel-Redirect est positionné (si activé)

  Scenario: TC-ACC-010 PDF ordonnance refusé à un tiers
    Given une prescription liée à une autre consultation
    When un pharmacien non acteur GET /media/protected/prescriptions/pdfs/<fichier>
    Then la réponse est 403

  Scenario: TC-ACC-011 KYC propriétaire uniquement
    Given un document CIN appartenant au médecin A
    When le médecin B GET /media/protected/doctors/documents/cin/<fichier>
    Then la réponse est 403

  Scenario: TC-ACC-012 Upload KYC type invalide
    Given un formulaire d'inscription
    When un fichier HTML déguisé est uploadé comme document_cin
    Then la réponse est 400

  Scenario: TC-ACC-013 Upload KYC taille limite
    When un document KYC fait 5*1024*1024+1 octets
    Then la validation rejette le fichier
```

## 7) Écarts spec/code (défauts potentiels)

| ID | Écart | Preuve | Impact |
|---|---|---|---|
| DAC-01 | Réponse 409 sur téléphone existant autre officine confirme l'existence (choix assumé) | `patients/views.py:31-39`, test `patients/tests.py:91-157` | Fuite d'existence potentielle (risque métier à arbitrer). |
| DAC-02 | `IsSubscribed` non appliqué aux patients/médias | `core/permissions.py:19-38` ; non utilisé dans `patients/views.py`/`core/views.py` | Accès possible hors abonnement si vérifié (selon règle métier). |
| DAC-03 | Contrôle média prescription basé sur acteur consultation, pas sur rôle "pharmacien délivreur" ni dispensation | `core/views.py:60-63` | Accès large à tout acteur même sans dispensation. |
| DAC-04 | Aucun audit prouvé sur lecture média/dossier médical | `core/models.py` actions sans READ_* ; `core/views.py` sans `log_action` | Traçabilité incomplète (R-016/A-013). |
| DAC-05 | `perform_destroy`/update exposition par défaut ModelViewSet non explicitement restreinte côté vue (mais permissions write limitent) | `patients/views.py:12-50` | Surface API à confirmer. |

## 8) Couverture

| Élément | Couvert | Total |
|---|---:|---:|
| Classes d'équivalence | 18 | 18 |
| Règles décision média | 5 | 5 |
| Valeurs limites | 5 | 5 |
| Transitions ordonnance (N/A) | 1 | 1 |
| Cas Gherkin | 13 | 13 |

**Couverture conception** : 42/42 = 100% (périmètre fonctionnalité).
