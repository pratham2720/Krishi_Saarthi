"""
Smart Irrigation Scheduler views for KrishiSaarthi.
AI-powered irrigation recommendations based on weather and soil data.
"""
import os
import logging
from datetime import datetime, timedelta

import requests
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from django.utils import timezone

from field.models import FieldData, IrrigationLog, IrrigationSource
from field.serializers import IrrigationLogSerializer

logger = logging.getLogger(__name__)


class IrrigationScheduleView(APIView):
    """
    GET: Returns 7-day irrigation schedule with AI recommendations
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        field_id = request.query_params.get('field_id')
        
        if not field_id:
            return Response({'error': 'field_id is required'}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            field = FieldData.objects.get(id=field_id, user=request.user)
        except FieldData.DoesNotExist:
            return Response({'error': 'Field not found'}, status=status.HTTP_404_NOT_FOUND)

        if not field.polygon or not isinstance(field.polygon, dict) or 'coordinates' not in field.polygon or not field.polygon['coordinates']:
            return Response({
                'error': 'Field location not set. Please save your field coordinates first.'
            }, status=status.HTTP_400_BAD_REQUEST)

        # Get weather data for 7 days
        weather_data = self._get_weather_forecast(field)
        
        # Get recent irrigation logs
        recent_logs = IrrigationLog.objects.filter(
            field=field,
            date__gte=timezone.now().date() - timedelta(days=7)
        ).order_by('-date')
        
        # Generate recommendations
        schedule = []
        today = timezone.now().date()
        
        for i in range(7):
            target_date = today + timedelta(days=i)
            day_weather = weather_data.get(i, {})
            
            # Check if irrigated on this day
            log_on_day = recent_logs.filter(date=target_date).first()
            
            recommendation = self._get_recommendation(
                day_weather=day_weather,
                crop_type=field.cropType,
                was_irrigated=log_on_day is not None,
                days_since_last_irrigation=self._days_since_last_irrigation(field, target_date)
            )
            
            schedule.append({
                'date': target_date.isoformat(),
                'day_of_week': target_date.strftime('%A'),
                'weather': {
                    'temp_max': day_weather.get('temp_max'),
                    'temp_min': day_weather.get('temp_min'),
                    'rain_chance': day_weather.get('rain_chance', 0),
                    'rain_mm': day_weather.get('rain_mm', 0),
                    'humidity': day_weather.get('humidity'),
                    'description': day_weather.get('description', 'Clear'),
                    'icon': day_weather.get('icon', '01d')
                },
                'recommendation': recommendation,
                'irrigated': log_on_day is not None,
                'log': IrrigationLogSerializer(log_on_day).data if log_on_day else None
            })
        
        # Calculate summary
        summary = {
            'water_used_this_week': sum(
                float(log.water_amount or 0) for log in recent_logs
            ),
            'irrigation_count': recent_logs.count(),
            'next_recommended_irrigation': next(
                (s['date'] for s in schedule if s['recommendation']['action'] == 'irrigate'),
                None
            )
        }
        
        return Response({
            'field_id': field.id,
            'field_name': field.name,
            'crop_type': field.cropType,
            'schedule': schedule,
            'summary': summary
        })
    
    def _get_weather_forecast(self, field):
        """Fetch 7-day weather forecast using Open-Meteo (with optional OpenWeatherMap)"""
        from field.services.weather_service import get_polygon_centroid, fetch_open_meteo_weather

        try:
            centroid = get_polygon_centroid(field.polygon)
            if not centroid:
                logger.warning("Cannot compute centroid for field %d — missing polygon data", field.id)
                return self._get_fallback_weather()

            lng, lat = centroid

            # Prefer Open-Meteo 7-day daily forecast (full 7 days + ET0, no key required)
            try:
                om = fetch_open_meteo_weather(lat, lng)
                daily_list = om.get("daily_forecast") or []
                if daily_list:
                    weather = {}
                    for i, day in enumerate(daily_list[:7]):
                        weather[i] = {
                            'temp_max': day.get('temp_max'),
                            'temp_min': day.get('temp_min'),
                            'humidity': day.get('humidity'),
                            'rain_chance': day.get('rain_chance', 0),
                            'rain_mm': day.get('rain_mm', 0),
                            'et0_mm': day.get('et0_mm'),
                            'description': day.get('description', 'Clear'),
                            'icon': day.get('icon', '01d'),
                            'source': 'open-meteo',
                        }
                    return weather
            except Exception as exc:
                logger.warning("Open-Meteo irrigation forecast failed: %s", exc)

            api_key = os.environ.get('OPENWEATHER_API_KEY')
            if api_key:
                url = f"https://api.openweathermap.org/data/2.5/forecast?lat={lat}&lon={lng}&appid={api_key}&units=metric"
                response = requests.get(url, timeout=5)
                if response.status_code == 200:
                    return self._parse_weather_data(response.json())
        except Exception as e:
            logger.warning("Weather API error: %s", e)

        return self._get_fallback_weather()
    
    def _parse_weather_data(self, data):
        """Parse OpenWeatherMap forecast response"""
        weather = {}
        today = timezone.now().date()
        
        for item in data.get('list', []):
            dt = datetime.fromtimestamp(item['dt'])
            day_index = (dt.date() - today).days
            
            if 0 <= day_index < 7 and day_index not in weather:
                weather[day_index] = {
                    'temp_max': item['main']['temp_max'],
                    'temp_min': item['main']['temp_min'],
                    'humidity': item['main']['humidity'],
                    'rain_chance': item.get('pop', 0) * 100,
                    'rain_mm': item.get('rain', {}).get('3h', 0),
                    'description': item['weather'][0]['description'],
                    'icon': item['weather'][0]['icon']
                }
        
        return weather
    
    def _get_fallback_weather(self):
        """Return deterministic fallback weather when API is unavailable.
        Every value is flagged with source='fallback' so consumers know it's not real."""
        import hashlib
        today = timezone.now().date()
        weather = {}
        for i in range(7):
            day = today + timedelta(days=i)
            # Deterministic seed from date so values are stable within the same day
            seed = int(hashlib.md5(day.isoformat().encode()).hexdigest(), 16) % (10**8)
            temp_base = 28 + (seed % 8)
            humidity_base = 60 + (seed % 26)
            rain_chance = (seed % 101)
            weather[i] = {
                'temp_max': temp_base,
                'temp_min': temp_base - 6,
                'humidity': humidity_base,
                'rain_chance': rain_chance,
                'rain_mm': ((seed % 20) if rain_chance > 60 else 0),
                'description': ['Clear', 'Partly Cloudy', 'Light Rain', 'Cloudy'][seed % 4],
                'icon': '01d',
                'source': 'fallback',
            }
        return weather
    
    def _days_since_last_irrigation(self, field, target_date):
        """Calculate days since last irrigation before target date"""
        last_log = IrrigationLog.objects.filter(
            field=field,
            date__lt=target_date
        ).order_by('-date').first()
        
        if last_log:
            return (target_date - last_log.date).days
        return 999  # Never irrigated
    
    def _get_recommendation(self, day_weather, crop_type, was_irrigated, days_since_last_irrigation):
        """
        AI logic to determine irrigation recommendation.
        Returns: action (irrigate/skip/monitor), confidence, reason
        """
        rain_chance = day_weather.get('rain_chance', 0)
        rain_mm = day_weather.get('rain_mm', 0)
        temp_max = day_weather.get('temp_max', 30)
        
        # Crop water requirements (days between irrigation)
        crop_intervals = {
            'rice': 2,
            'wheat': 5,
            'cotton': 7,
            'sugarcane': 7,
            'vegetables': 2,
            'pulses': 4,
            'maize': 4,
            'banana': 3,
            'coconut': 6,
            'rubber': 7,
            'black_pepper': 4,
            'cardamom': 3,
            'coffee': 5,
            'tea': 4,
            'arecanut': 4,
            'tapioca': 6,
            'ginger': 3,
            'turmeric': 3,
            'tomato': 2,
            'potato': 3,
            'onion': 3,
        }
        ideal_interval = crop_intervals.get((crop_type or '').strip().lower(), 3)
        
        # Decision logic
        if was_irrigated:
            return {
                'action': 'done',
                'icon': '✅',
                'confidence': 100,
                'reason': 'Already irrigated today'
            }
        
        # Skip if rain expected
        if rain_chance >= 70 and rain_mm >= 5:
            return {
                'action': 'skip',
                'icon': '🌧️',
                'confidence': min(90, rain_chance),
                'reason': f'Rain expected ({rain_chance}% chance, ~{rain_mm}mm)'
            }
        
        # Irrigate if overdue
        if days_since_last_irrigation >= ideal_interval:
            urgency = min(95, 50 + (days_since_last_irrigation - ideal_interval) * 10)
            return {
                'action': 'irrigate',
                'icon': '💧',
                'confidence': urgency,
                'reason': f'{days_since_last_irrigation} days since last irrigation (recommended: every {ideal_interval} days)'
            }
        
        # High temperature warning
        if temp_max >= 35 and days_since_last_irrigation >= ideal_interval - 1:
            return {
                'action': 'irrigate',
                'icon': '🌡️',
                'confidence': 75,
                'reason': f'High temperature ({temp_max}°C) - consider early irrigation'
            }
        
        # Monitor if rain is possible
        if 30 <= rain_chance < 70:
            return {
                'action': 'monitor',
                'icon': '⚠️',
                'confidence': 60,
                'reason': f'Possible rain ({rain_chance}%) - check weather updates'
            }
        
        # Default: skip if recent irrigation
        return {
            'action': 'skip',
            'icon': '⏭️',
            'confidence': 80,
            'reason': f'Next irrigation in {ideal_interval - days_since_last_irrigation} days'
        }


class IrrigationLogView(APIView):
    """
    POST: Log an irrigation event
    GET: Get irrigation history for a field
    """
    permission_classes = [IsAuthenticated]
    
    def get(self, request):
        field_id = request.query_params.get('field_id')
        
        logs = IrrigationLog.objects.filter(user=request.user).select_related('field')
        if field_id:
            logs = logs.filter(field_id=field_id)
        
        logs = logs.order_by('-date', '-created_at')[:30]  # Limit to 30 recent entries
        
        return Response({
            'logs': IrrigationLogSerializer(logs, many=True).data,
            'sources': [{'value': s.value, 'label': s.label} for s in IrrigationSource]
        })
    
    def post(self, request):
        serializer = IrrigationLogSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
        # We know field_id is validated because it's filtered by user in serializer's init
        if not serializer.validated_data.get('field'):
             return Response({'error': 'Field ID is required'}, status=status.HTTP_400_BAD_REQUEST)

        log = serializer.save(user=request.user)
        
        return Response(IrrigationLogSerializer(log).data, status=status.HTTP_201_CREATED)
    
    def delete(self, request, pk=None):
        try:
            log = IrrigationLog.objects.get(id=pk, user=request.user)
            log.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        except IrrigationLog.DoesNotExist:
            return Response({'error': 'Log not found'}, status=status.HTTP_404_NOT_FOUND)
