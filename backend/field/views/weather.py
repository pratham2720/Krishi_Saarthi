import logging
import requests
from django.shortcuts import get_object_or_404
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import IsAuthenticated

from field.models import FieldData
from field.services.weather_service import fetch_weather_for_coords, get_polygon_centroid

logger = logging.getLogger(__name__)


class WeatherView(APIView):
    """Fetch live current weather, hourly & 7-day forecast, and soil/ET0 data
    based on coordinates (lat/lon) or field_id."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        lat = request.query_params.get('lat')
        lon = request.query_params.get('lon')
        field_id = request.query_params.get('field_id')

        if (not lat or not lon) and field_id:
            field = get_object_or_404(FieldData, id=field_id, user=request.user)
            centroid = get_polygon_centroid(field.polygon)
            if centroid:
                lon, lat = centroid[0], centroid[1]

        if not lat or not lon:
            return Response(
                {"error": "lat and lon query parameters are required"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            lat_f = float(lat)
            lon_f = float(lon)
        except (TypeError, ValueError):
            return Response(
                {"error": "lat and lon must be valid numbers"},
                status=status.HTTP_400_BAD_REQUEST
            )

        if not (-90 <= lat_f <= 90 and -180 <= lon_f <= 180):
            return Response(
                {"error": "lat/lon coordinates out of range"},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            data = fetch_weather_for_coords(lat_f, lon_f)
            return Response(data)
        except requests.RequestException as e:
            logger.error("Weather request failed: %s", e, exc_info=True)
            return Response(
                {"error": "Weather service unreachable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        except Exception:
            logger.exception("Unexpected error in WeatherView")
            return Response(
                {"error": "Internal server error"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
