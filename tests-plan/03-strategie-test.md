# 03 - Stratégie de test (ISTQB)

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Sources : `tests-plan/00-inventaire.md`, `tests-plan/01-exigences.md`, `tests-plan/02-revue.md`, `README.md:25-118`, code/config cités.
- Statut : proposition de stratégie **reconstruite** (aucune stratégie de test formelle versionnée trouvée ; rapport/user stories INTROUVABLE). À valider par l'encadrant.

## 1. Objectif et périmètre

### Objectif
Vérifier, de façon traçable et basée sur les risques, que CPharma couvre les exigences reconstruites R-001..R-020 (`tests-plan/01-exigences.md`) : authentification/OTP, RBAC, consultation, signalisation WebRTC, prescription signée RSA-PSS, vérification ordonnance, protection des médias/données médicales, audit, paiements/abonnements.

### Périmètre inclus
| Élément | Preuve |
|---|---|
| API REST Django/DRF (auth, patients, consultations, prescriptions, paiements, médias protégés) | `backend/config/urls.py:6-13` |
| WebSockets Channels (file d'attente + signalisation WebRTC) | `backend/config/asgi.py:20-24` ; `backend/apps/consultations/routing.py:5-9` |
| Auth JWT cookie HttpOnly + contrôle origine | `backend/apps/core/authentication.py:41-75` ; `backend/config/settings.py:173-179` |
| PKI ordonnance (RSA-PSS/SHA-256), PDF/hash | `backend/apps/prescriptions/views.py:29-104,128-240` |
| Stockage/chiffrement données médicales (Fernet) | `backend/config/settings.py:21-29` ; `backend/apps/patients/tests.py:158-201` |
| Frontend React (routes/guards, flux critiques) | `frontend/src/App.tsx:35-99` ; `frontend/src/services/api.ts:1-41` |
| Infra déploiement (Docker/Nginx/TURN) en smoke/sanité | `docker-compose.yml:3-90` ; `frontend/nginx.conf:1-51` |

### Hors périmètre (pour cette stratégie, sauf demande)
- Pénétration test externe complet / DAST outillé : INTROUVABLE en outillage projet (`tests-plan/00-inventaire.md`).
- Test de charge/perf formel (pas d'outil ni SLO). INTROUVABLE.
- Conformité réglementaire Tunisienne formelle (texte non fourni). INTROUVABLE.
- Code de production modifié.

## 2. Hypothèses et contraintes

| ID | Hypothèse / contrainte | Impact |
|---|---|---|
| H-01 | Exigences reconstruites à valider par l'encadrant (pas de rapport versionné). | Risque de mauvaise priorité. |
| H-02 | Environnement de test local disponible via venv Windows / Docker ; CI de référence = GitHub Actions. | Choix commandes. Preuve : `backend/venv_win/Scripts/python.exe` (observé), `.github/workflows/ci.yml:38-52`. |
| H-03 | DB de test = SQLite via `config.test_settings` (comme CI). | Écarts possibles vs PostgreSQL prod (`docker-compose.yml:4-18`). |
| H-04 | Pas de service mail/SMS réel en test ; OTP mail mocké. | Tests OTP déterministes (`backend/apps/accounts/tests.py:302,339,364`). |
| H-05 | WebRTC P2P réel (DTLS/SRTP) non observable par tests Django unitaires ; signalisation oui. | Besoin tests système manuel/E2E. |
| H-06 | Les 5 fichiers frontend modifiés non committés sont hors périmètre des modifications. | Ne pas les inclure dans commits/constats de régression non demandés. |

## 3. Niveaux de test (ISTQB)

| Niveau | Objectif | Cibles / preuve | Outil/commande | Statut actuel |
|---|---|---|---|---|
| Composant (unitaire) | Valider logique isolée (services, validateurs, permissions, serializers). | `backend/apps/core/services/document_service.py:25-83` ; `backend/apps/accounts/services/otp_service.py:55-169` ; `backend/apps/core/authentication.py:41-75` | `manage.py test` (Django) | Partiel (couvert indirectement par tests API ; peu d'unitaires purs). |
| Intégration | Valider interactions API+DB+permissions+serializers+audit. | `backend/apps/accounts/tests.py`, `patients/tests.py`, `consultations/tests.py`, `prescriptions/tests.py`, `core/tests.py` (`tests-plan/00-inventaire.md`). | `python manage.py test --settings=config.test_settings -v 2` (`.github/workflows/ci.yml:49-52`) | **46 tests OK** observés (47.145s, 2026-12-12). |
| Intégration système (WS/temps réel) | Valider auth WS, routage, groupes, signalisation. | `backend/apps/consultations/consumers.py:6-170` ; `backend/apps/consultations/routing.py:5-9` ; `backend/apps/accounts/middleware.py:40-68` | Django Channels tests / test manuel | **INTROUVABLE** en tests automatisés WS. |
| Système / E2E | Valider parcours bout-en-bout (inscription->consultation->signature->vérification). | Routes front `frontend/src/App.tsx:35-99` ; API `backend/config/urls.py:6-13` | Manuel + éventuel Playwright (INTROUVABLE). | Partiel manuel (non tracé ici). |
| Acceptation | Valider critères métier/légaux avec encadrant. | R-020, R-021, R-022, R-017 (`tests-plan/01-exigences.md`). | Revue + démonstration | Non réalisé. |

## 4. Types de test

| Type | Priorité | Focus | Preuve / justification |
|---|---|---|---|
| Fonctionnel | Haute | CRUD/flux métier (consultation, prescription, vérification, dispense). | R-001,R-005,R-006,R-008,R-011,R-017. |
| Sécurité (RBAC/IDOR/auth) | Critique | Rôles, IsVerified, propriété ressource, média protégé, CSRF cookie/origin. | R-002..R-004,R-007,R-011,R-012,R-014,R-015 ; `backend/apps/core/permissions.py:5-38`. |
| Sécurité (cryptographie/intégrité) | Critique | RSA-PSS, hash PDF, immuabilité clé signature, anti-falsification. | R-009,R-010 ; `backend/apps/prescriptions/views.py:29-57,95-104`. |
| Confidentialité données | Critique | Fernet au repos, pas de fuite cross-officine, logs sans JWT. | R-012,R-013 ; `backend/apps/patients/tests.py:91-201` ; `backend/apps/accounts/tests.py:631-653`. |
| Fiabilité/résilience | Haute | Coupure WebRTC, expiration JWT en consultation, reconnexion WS. | A-006,A-007,A-012 (`tests-plan/02-revue.md`). |
| Performance | Moyenne (à cadrer) | Temps réponse API, signalisation, upload PDF 10Mo. | Limites connues : PDF 10Mo `backend/apps/prescriptions/views.py:25` ; SLO INTROUVABLE. |
| Compatibilité | Moyenne | Navigateurs WebRTC/WebCrypto (Chrome/Firefox/Edge), mobile. | Web Crypto/RSA-PSS côté front (`README.md:42`) ; matrice navigateur INTROUVABLE. |
| Utilisabilité/Accessibilité | Basse (à cadrer) | Parcours inscription/consultation ; critères a11y non spécifiés. | INTROUVABLE. |
| Régression | Haute | Suite Django existante + ajout cas manquants. | 46 tests existants (`tests-plan/00-inventaire.md`). |

## 5. Analyse de risque et priorisation

### Échelle
- Gravité G : 1=Faible, 2=Moyenne, 3=Élevée, 4=Critique.
- Probabilité P : 1=Faible, 2=Moyenne, 3=Élevée.
- Exposition = G x P (max 12). Priorité test : P1 >= 8, P2 = 4-6, P3 <= 3.

| Risque | Exigences | G | P | Exposition | Priorité |
|---|---|---:|---:|---:|---|
| Ordonnance falsifiée / signature contournée | R-009,R-010,R-011 | 4 | 2 | 8 | P1 |
| Fuite données médicales/KYC (média, IDOR, SQL/logs) | R-012,R-013,R-003 | 4 | 2 | 8 | P1 |
| Prise de session / CSRF cookie JWT | R-002 | 4 | 2 | 8 | P1 |
| Accès non autorisé (RBAC/IsVerified) | R-003,R-004,R-007 | 3 | 2 | 6 | P2 |
| Indisponibilité auth (lockout abusif) / brute force OTP | R-015,R-001 | 3 | 2 | 6 | P2 |
| Rupture flux consultation (coupure WS/JWT expiré) | R-006,R-007,A-006,A-007 | 3 | 2 | 6 | P2 |
| Incohérence paiement/consultation/commission | R-017 | 3 | 2 | 6 | P2 |
| Ordonnance expirée utilisée (absence règle) | R-021 | 3 | 2 | 6 | P2 |
| Sur-délivrance / dispensation non maîtrisée | R-022 | 3 | 2 | 6 | P2 |
| Régression UI front (dépendances non installées CI locale) | routes/front | 2 | 2 | 4 | P2 |
| Incohérence doc/config déploiement | R-018 | 2 | 2 | 4 | P3 |

Calcul exemple : "Ordonnance falsifiée" = G 4 (impact légal/santé) x P 2 (surface crypto/upload) = 8 => P1.

## 6. Environnement et données de test

| Élément | Valeur | Preuve |
|---|---|---|
| OS exécution observée | Windows (PowerShell) | session outil |
| Python local | `backend/venv_win/Scripts/python.exe` (présent) | inventaire observé |
| Config test Django | `config.test_settings` (SQLite, throttle désactivé, `USE_X_ACCEL_REDIRECT=True`) | `backend/config/test_settings.py:1-23` |
| Commande backend | `python manage.py test --settings=config.test_settings -v 2` | `.github/workflows/ci.yml:52` |
| Commande frontend | `npm run test` (Vitest) ; dépendances non installées localement | `frontend/package.json:11` ; résultat brut `tests-plan/00-inventaire.md` |
| Docker stack | db postgres/redis/turn/backend/frontend | `docker-compose.yml:3-90` |
| Données sensibles | Données médicales/ordonnances : utiliser jeux synthétiques uniquement. | R-013, R-012 |

## 7. Critères d'entrée / sortie

### Entrée (début d'une campagne)
- Branche de test active (`tests/strategie-istqb`).
- Environnement exécutable (venv Python ou Docker) ; variables minimales test connues (`.github/workflows/ci.yml:40-45`).
- Exigences R-001..R-020 revues au minimum par l'encadrant (statut "reconstruite" levé ou assumé).

### Sortie (fin de campagne / étape)
- 100% des cas P1 exécutés ; >= 95% P2 exécutés (hypothèse seuil à valider).
- Aucun défaut Critique/Élevé ouvert sur R-002,R-009,R-010,R-012,R-013.
- Résultats bruts consignés (commande + sortie).
- Anomalies tracées vers exigence + cas de test.
- Questions non résolues listées (pas d'invention).

## 8. Livrables de test prévus

| Livrable | Contenu | Statut |
|---|---|---|
| `tests-plan/00-inventaire.md` | Inventaire + exécution existants | Fait |
| `tests-plan/01-exigences.md` | Exigences reconstruites + risque | Fait |
| `tests-plan/02-revue.md` | Revue C1-C5 + anomalies + questions | Fait (non commité) |
| `tests-plan/03-strategie-test.md` | Ce document | Ce livrable |
| `tests-plan/04-cas-de-test.md` | Cas de test détaillés (boîte noire, par exigence/risque) | Prochain (si go) |
| `tests-plan/05-tracabilite.md` | Matrice exigences <-> cas <-> résultats | À prévoir |

## 9. Questions à poser (bloquantes pour la suite)

1. Validez-vous les priorités P1/P2/P3 et l'échelle GxP ?
2. Quel environnement est de référence pour la recette : SQLite local, Docker PostgreSQL complet, ou les deux ?
3. Faut-il inclure des tests WebSocket automatisés (Channels testing) dans le périmètre du PFE ?
4. Faut-il produire des cas de test manuels E2E frontend (navigateur) en plus des cas API ?
5. Les exigences R-021/R-022/R-023 (expiration/dispensation/idempotence) sont-elles dans le périmètre attendu ou hors périmètre ?
