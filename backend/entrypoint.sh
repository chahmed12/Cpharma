#!/bin/sh
set -e

echo "Attente de la base de données PostgreSQL sur ${POSTGRES_HOST}:${POSTGRES_PORT}..."
while ! nc -z "${POSTGRES_HOST}" "${POSTGRES_PORT}"; do
  sleep 0.1
done
echo "PostgreSQL est prêt !"

echo "Application des migrations Django..."
python manage.py migrate --no-input

echo "Collecte des fichiers statiques..."
python manage.py collectstatic --no-input

echo "Lancement du serveur Daphne sur le port 8000..."
exec daphne -b 0.0.0.0 -p 8000 config.asgi:application
