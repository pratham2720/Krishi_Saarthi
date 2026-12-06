from django.apps import AppConfig
import logging

logger = logging.getLogger(__name__)


class FieldConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'field'

    def ready(self):
        logger.info("Field app ready (satellite/climate powered by ORNL MODIS + Open-Meteo).")
