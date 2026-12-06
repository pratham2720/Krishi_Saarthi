#!/bin/bash
set -e

echo "=== KrishiSaarthi Backend Entrypoint ==="

# Wait for database, migrate, and seed schemes in a single Python process for fast cold boots
python -c "
import time, os, sys
import django

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'KrishiSaarthi.settings')
django.setup()

from django.db import connections
from django.core.management import call_command

print('Waiting for database...')
for i in range(30):
    try:
        connections['default'].cursor()
        print('Database ready!')
        break
    except Exception:
        print(f'  Waiting... ({i+1}/30)')
        time.sleep(2)
else:
    print('ERROR: Database not available after 60s')
    sys.exit(1)

print('Running migrations...')
call_command('migrate', interactive=False)

from finance.models import GovernmentScheme
if GovernmentScheme.objects.count() == 0:
    print('Seeding government schemes...')
    try:
        call_command('seed_schemes')
    except Exception as exc:
        print(f'Seed schemes skipped: {exc}')

if os.environ.get('DJANGO_SUPERUSER_USERNAME') and os.environ.get('DJANGO_SUPERUSER_PASSWORD'):
    print('Ensuring superuser exists...')
    try:
        call_command('createsuperuser', interactive=False)
    except Exception:
        pass
"

# Collect static files only if missing (Dockerfile already builds /app/staticfiles)
if [ ! -d "/app/staticfiles/admin" ]; then
    echo "Collecting static files..."
    python manage.py collectstatic --noinput 2>/dev/null || true
fi

echo "=== Starting server ==="
exec "$@"
