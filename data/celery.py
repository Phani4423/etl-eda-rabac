from __future__ import annotations
import os
import multiprocessing

# Set multiprocessing start method to 'spawn' for Windows compatibility
multiprocessing.set_start_method('spawn', force=True)

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')


app = Celery('data')
app.config_from_object('django.conf:settings', namespace='CELERY')
app.autodiscover_tasks()
