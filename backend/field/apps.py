from django.apps import AppConfig
import os
import logging
logger = logging.getLogger(__name__)

class FieldConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'field'

    def ready(self):
        try:
            project_id = os.environ.get('GEE_PROJECT')
            creds_file = os.environ.get('GOOGLE_APPLICATION_CREDENTIALS')
            ee_creds_path = os.path.expanduser('~/.config/earthengine/credentials')
            if not project_id and not creds_file and not os.path.exists(ee_creds_path):
                logger.info("Earth Engine credentials not configured; skipping startup init (using MODIS/Open-Meteo).")
                return

            import ee
            # Attempt to initialize Earth Engine
            # This requires GOOGLE_APPLICATION_CREDENTIALS or gcloud auth
            try:
                if not project_id:
                    logger.warning("GEE_PROJECT not set in .env, defaulting to 'nabard-field-data'")
                    project_id = "nabard-field-data"
                
                logger.info("Attempting to initialize Earth Engine with project: %s", project_id)
                ee.Initialize(project=project_id)
                logger.info("Earth Engine initialized successfully with project: %s", project_id)
            except ee.EEException as e:
                logger.error("Earth Engine initialization failed (EEException): %s", e)
                logger.error("Make sure you have run 'earthengine authenticate' and your GEE_PROJECT has Earthengine API enabled.")
                logger.warning("Earth Engine features will be disabled.")
            except Exception as e:
                logger.error("Earth Engine initialization failed (General): %s", e)
        except ImportError:
            logger.warning("earthengine-api not installed. Earth Engine features disabled.")
        except Exception as e:
            logger.error("Unexpected error in FieldConfig.ready: %s", e)