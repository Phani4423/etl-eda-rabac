from __future__ import annotations
import os
import platform
import multiprocessing

# Set multiprocessing start method to 'spawn' for Windows compatibility
if platform.system() == 'Windows':
    multiprocessing.set_start_method('spawn', force=True)

from celery import Celery

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'data.settings')


app = Celery('data')
app.config_from_object('django.conf:settings', namespace='CELERY')

# Use solo pool on Windows to avoid multiprocessing issues
if platform.system() == 'Windows':
    app.conf.update(
        worker_pool='solo',
    )

app.autodiscover_tasks()
