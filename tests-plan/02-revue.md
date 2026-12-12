# 02 - Revue des exigences (checklist C1-C5)

- Date : 2026-12-12
- Branche : `tests/strategie-istqb`
- Entrées : `tests-plan/01-exigences.md` (reconstruites), `README.md:25-118`, code cité ci-dessous.
- Périmètre : revue statique (pas de modification du code). Aucune exécution destructive.

## Checklist appliquée

### C1 — Termes ambigus
| Élément | Constat | Référence |
|---|---|---|
| "Hautement Sécurisée / Inviolable" | Non mesurable (aucun seuil, aucun périmètre d'attaque, aucune norme). | `README.md:10`, `README.md:37` |
| "ultra-stable" | Non mesurable (pas de SLO/MTBF/temps de reconnexion mesuré). | `README.md:27` |
| "Production-Ready" | Ambigu (pas de critères d'exploitation : supervision, sauvegarde, PRA, SLO). | `README.md:18`, `README.md:63` |
| "HD" (vidéo) | Pas de définition (résolution, fps, bitrate). | `README.md:32` |
| "instantanément" (signalement) | Pas de latence max. | `README.md:33` |
| "rapide" (validation ordonnance) | Pas de temps max. | `README.md:54` |
| "parfaitement" (numériser la chaîne) | Ininterprétable comme critère de test. | `README.md:27` |
| "automatiquement / automatiquement" (fallback, attente, extinction) | Comportement partiel seulement spécifié. | `README.md:32`, `README.md:33`, `README.md:112` |

### C2 — Cohérence avec le code et le rapport
| Élément | Constat | Référence |
|---|---|---|
| Version React | README affiche "React 18" ; package déclare React 19.2.4. | `README.md:15`, `README.md:60` ; `frontend/package.json:16-18` |
| Version Django | README affiche "Django 5" ; dépendance = Django 4.2.9. | `README.md:16`, `README.md:61` ; `backend/requirements.txt:12` |
| "Sans exécution inline" (CSP) | README l'affirme ; CSP Nginx autorise `'unsafe-inline'` pour `style-src`. | `README.md:46` ; `frontend/nginx.conf:11` |
| "Création admin du portail" (createsuperuser) | README l'indique ; inscription rôle ADMIN refusée côté API (cohérent mais à expliciter : admin créé hors flux public). | `README.md:96-100` ; `backend/apps/accounts/tests.py:107-117` |
| "Ordonnance marquée is_dispensed=True pour bloquer la sur-délivrance" | Champ existe ; endpoint/action de dispensation côté API non trouvé. | `README.md:54` ; `backend/apps/prescriptions/models.py:34` ; recherche `def dispense` dans `backend/apps/prescriptions/views.py` : INTROUVABLE |
| "Système financier atomisé" (consultation + paiement + commission) | Modèles/routes paiement existent ; preuve transactionnelle bout-en-bout consultation->paiement->commission INTROUVABLE. | `README.md:55-56` ; `backend/apps/payments/urls.py:11-26` ; `backend/apps/payments/views.py:22,80-82` |
| Chiffrement "AES-128-CBC" annoncé | README annonce Fernet "AES-128-CBC" ; implémentation repose sur `FERNET_KEY`/`django-fernet-fields` (Fernet = AES-128-CBC + HMAC, détail crypto à confirmer par spec lib). | `README.md:118` ; `backend/config/settings.py:21-29` ; `backend/requirements.txt:48` |
| "Endpoint verify anti-MITM côté navigateur" | Backend expose `verify/{hash}` (retourne signature + clé publique) ; contrôle crypto côté navigateur non vérifié dans ce livrable. | `README.md:44` ; `backend/apps/prescriptions/views.py:242-287` ; frontend vérif : INTROUVABLE (non audité) |

### C3 — Cas oubliés (dont cas imposés)

| Cas | Constat | Référence |
|---|---|---|
| Coupure WebRTC | Consumer WS retire du groupe à la déconnexion mais ne change pas l'état consultation ; pas de reprise/timeout métier visible. | `backend/apps/consultations/consumers.py:121-123` |
| Token JWT expiré en consultation | Access token 60 min, refresh 7 jours ; middleware WS authentifie au connect seulement (pas de ré-auth pendant session). Impact sur appel long / reconnexion non spécifié. | `backend/config/settings.py:155-156` ; `backend/apps/accounts/middleware.py:40-68` |
| Double signature / double soumission | Une seule ordonnance par consultation (OneToOne + contrôle applicatif) ; pas d'idempotency key pour retry réseau, pas de verrou explicite hors contrainte DB. | `backend/apps/prescriptions/models.py:11-15` ; `backend/apps/prescriptions/views.py:206-210` ; `backend/apps/prescriptions/tests.py:190-232` |
| Ordonnance expirée | Aucun champ/contrôle d'expiration. Vérification/affichage ne teste pas une date de validité. | `backend/apps/prescriptions/models.py:4-38` ; `backend/apps/prescriptions/views.py:242-287` |
| Consultation déjà ACTIVE quand médecin se déconnecte | Non spécifié. | `backend/apps/consultations/views.py:105-151` ; `backend/apps/consultations/consumers.py:121-123` |
| Paiement confirmé mais consultation non terminée (et inverse) | Cohérence transactionnelle bout-en-bout non prouvée. | `README.md:55-56` ; `backend/apps/payments/views.py:22,80-82` |
| Renouvellement clé publique médecin après signature | Géré par snapshot `signer_public_key` (bon point). | `backend/apps/prescriptions/views.py:212-217` ; `backend/apps/prescriptions/tests.py:226-231` |
| Utilisateur non vérifié tente WS/vidéo | WS n'applique pas `IsVerified` (seulement utilisateur authentifié + participant). | `backend/apps/consultations/consumers.py:95-120` ; `backend/apps/core/permissions.py:5-16` |

### C4 — Testabilité
| Exigence | Verdict | Commentaire |
|---|---|---|
| R-001 à R-016, R-020 | Testables | Critères observables (codes HTTP, DB, cookies, groupes WS, champs). |
| R-017 | Partiellement testable | Statut/extension abonnement testables ; atomicité bout-en-bout non spécifiée ni instrumentée. |
| R-018 | Partiellement testable | Headers/healthchecks testables ; "production-ready" non testable. |
| R-019 | Faiblement testable | DTLS/SRTP est une propriété navigateur ; backoff "jusqu'à 30s" à mesurer avec instrumentation. |
| R-021-R-023 | Non testables en l'état | Exigences absentes/non formalisées. |

### C5 — Limites précises
| Sujet | Limite observée / manquante | Référence |
|---|---|---|
| OTP | TTL code 10 min, cooldown 60s, max 5 tentatives, reset vérifié 15 min. | `backend/apps/accounts/services/otp_service.py:15-21` |
| Login lockout | 5 échecs, fenêtre 900s. | `backend/apps/accounts/views.py:78-93` |
| JWT | Access 60 min, refresh 7 jours. | `backend/config/settings.py:155-156` |
| Upload KYC | max 5 Mo ; types PDF/JPEG/PNG. | `backend/apps/core/services/document_service.py:16-22` |
| PDF ordonnance | max 10 Mo ; MIME PDF ; hash SHA-256 vérifié. | `backend/apps/prescriptions/views.py:25,83-104` |
| Signature | RSA-PSS SHA-256, saltLength=32. | `backend/apps/prescriptions/views.py:29-57` |
| Expiration ordonnance | INTROUVABLE (aucune limite). | `backend/apps/prescriptions/models.py:4-38` |
| Durée max consultation / timeout WS | INTROUVABLE. | `backend/apps/consultations/consumers.py:89-170` (extrait) |
| Nombre max participants WS | Implicite 2 (médecin+pharmacien) via contrôle identité ; pas de règle explicite de concurrence. | `backend/apps/consultations/consumers.py:111-116` |
| Politique mot de passe | Validateurs Django configurés (min length etc.) mais seuil exact non résumé dans README ; test observe rejet < 10 chars. | `backend/config/settings.py:189-202` ; `backend/apps/accounts/tests.py:119-131` |

## Registre des anomalies

| ID | Exigence | Question checklist | Problème | Cas concret | Statut proposé |
|---|---|---|---|---|---|
| A-001 | R-018 / README global | C1 | Termes non mesurables ("Hautement Sécurisée", "Inviolable", "Production-Ready", "ultra-stable", "HD", "instantanément"). | Une démo "fonctionne" mais ne prouve ni sécurité ni stabilité ni performance. | À reformuler (critères mesurables/SLO). |
| A-002 | R-018 | C2 | Incohérence versions README vs dépendances réelles. | README annonce React 18 / Django 5 ; code utilise React 19.2.4 et Django 4.2.9. | À corriger dans la doc (après validation). |
| A-003 | R-012/R-018 | C2 | README affirme "CSP stricte sans exécution inline" mais `style-src` autorise `'unsafe-inline'`. | Un style inline injecté passe la CSP ; l'affirmation doc est fausse. | À corriger (doc ou CSP). |
| A-004 | R-022 | C2/C3 | "Bloquer la sur-délivrance" annoncé, mais endpoint de dispensation INTROUVABLE. | Un pharmacien ne peut pas marquer une ordonnance délivrée via API trouvée ; ou le flux réel est hors dépôt. | À clarifier / implémenter / documenter. |
| A-005 | R-017 | C2/C4 | Atomicité "consultation WebRTC aboutie + statut payé + calcul commission" non prouvée. | Paiement confirmé mais statut consultation incohérent en cas d'erreur intermédiaire. | À spécifier + tester transactionnellement. |
| A-006 | R-007 | C3 | Coupure WebRTC non gérée métier : déconnexion WS retire du groupe sans transition d'état consultation. | Médecin perd le réseau en consultation ACTIVE ; consultation reste ACTIVE indéfiniment, pharmacien bloqué. | À spécifier (timeout/reprise/statut). |
| A-007 | R-002/R-007 | C3 | Expiration JWT pendant consultation non traitée. Access token 60 min ; WS authentifié au connect seulement. | Consultation > 60 min ou refresh raté : appels API échouent (401), reconnexion WS potentiellement refusée après expiration. | À spécifier (refresh silencieux, reconnexion, UX). |
| A-008 | R-010 | C3 | "Double signature" partiellement couverte : doublon consultation bloqué, mais pas d'idempotence de soumission (retry). | Double clic/retry réseau POST création ordonnance => deuxième requête peut échouer en 400 après succès partiel côté client ; pas de reçu idempotent. | À préciser (idempotency key / UX). |
| A-009 | R-021 | C3 | Aucune expiration d'ordonnance. | Ordonnance ancienne toujours `is_valid` côté signature et vérifiable ; risque d'usage hors fenêtre clinique/légale. | À spécifier (durée de validité). |
| A-010 | R-007/R-003 | C2/C3 | WS WebRTC contrôle participant/auth mais pas `IsVerified`. | Compte non vérifié mais authentifié/participant (cas anormal) pourrait accéder au signaling. | À décider (exiger IsVerified). |
| A-011 | R-011 | C4 | "Vérification pharmacien anti-MITM côté navigateur" non prouvée par test automatisé. | Backend renvoie données ; si le frontend n'effectue pas la vérification crypto, l'affichage peut être trompeur. | À tester E2E/manuel. |
| A-012 | R-019 | C1/C4 | "Chiffré de bout-en-bout (DTLS/SRTP)" et "backoff jusqu'à 30s" non démontrés par tests projet. | Configuration TURN/STUN incorrecte ou régression reconnexion non détectée. | À instrumenter/tester. |
| A-013 | R-016 | C5 | AuditLog existe mais couverture des actions "toutes les actions sensibles" non démontrée exhaustivement. | Certaines actions sensibles (lecture dossier médical, dispensation) sans trace prouvée. | À définir matrice d'audit. |
| A-014 | R-012 | C5 | Politique d'autorisation média dépend de rôles/relations ; cas "ordonnance orpheline / consultation supprimée" à confirmer. | Document média accessible ou bloqué de façon inattendue selon relation consultation. | À tester (cas limites). |

## Questions à poser à l'encadrant

1. Existe-t-il un rapport PFE / cahier des charges / backlog officiel avec exigences numérotées ? (source de vérité attendue ; actuellement INTROUVABLE dans le dépôt)
2. Quelle est la durée de validité légale d'une ordonnance en Tunisie dans ce contexte (heures/jours) ? Faut-il un champ d'expiration (`valid_until`) ?
3. Le flux de "délivrance" (dispensation) doit-il exister comme endpoint API ? Qui le déclenche (pharmacien uniquement) et quelles transitions d'état sont attendues ?
4. Une ordonnance peut-elle être rééditée/annulée/remplacée après signature ? Ou l'immuabilité est-elle absolue ?
5. La vérification cryptographique côté pharmacien doit-elle être faite uniquement côté serveur, uniquement côté navigateur, ou les deux (défense en profondeur) ?
6. Quelles sont les exigences de disponibilité/performance : latence max signalisation, temps max de reconnexion WebRTC/WS, débit vidéo minimal, nombre d'utilisateurs simultanés ?
7. Quel est le comportement attendu en cas de coupure réseau pendant une consultation ACTIVE (timeout, reprise, annulation, facturation) ?
8. Un token JWT expiré pendant une consultation doit-il interrompre l'appel vidéo ? Comment le refresh doit-il se comporter côté WS ?
9. Le rôle "admin" doit-il pouvoir consulter les données médicales/ordonnances ? (impact confidentialité/RBAC)
10. Les consentements légaux doivent-ils être versionnés/renouvelés lors d'une mise à jour CGU/contrat ? Quelle preuve juridique est attendue ?
11. Le paiement est-il réel ou simulé en périmètre PFE ? L'atomicité consultation/paiement/commission est-elle une exigence contractuelle ?
12. Quelles données sont considérées "données médicales sensibles" (champs patient, PDF ordonnance, messages chat, journaux) et quelle politique de conservation/suppression s'applique ?
