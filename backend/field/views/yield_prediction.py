"""
Crop Yield Estimation views for KrishiSaarthi.

TRANSPARENCY NOTE:
This module uses a rule-based approach, NOT a trained ML model.
Yield is estimated by:
  1. Fetching real NDVI time series from Google Earth Engine (when available).
  2. Applying published crop-specific base yields (ICAR data) scaled by NDVI.
  3. Adjusting for vegetation trend direction.

When Earth Engine data is unavailable, a deterministic fallback is used and
the response is marked with `ndvi_source: 'estimated'`.
"""
import logging
from datetime import timedelta

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from django.utils import timezone

from field.models import FieldData
from field.utils import fetchEEData, calculate_area_in_hectares

logger = logging.getLogger(__name__)


# Crop yield models: base yield (kg/hectare) at optimal NDVI (0.7)
CROP_YIELD_MODELS = {
    'rice': {'base_yield': 4500, 'ndvi_factor': 1.2, 'water_sensitive': True},
    'wheat': {'base_yield': 3500, 'ndvi_factor': 1.1, 'water_sensitive': False},
    'cotton': {'base_yield': 1800, 'ndvi_factor': 1.0, 'water_sensitive': False},
    'sugarcane': {'base_yield': 70000, 'ndvi_factor': 0.9, 'water_sensitive': True},
    'maize': {'base_yield': 5000, 'ndvi_factor': 1.15, 'water_sensitive': True},
    'soybean': {'base_yield': 2000, 'ndvi_factor': 1.1, 'water_sensitive': False},
    'groundnut': {'base_yield': 1500, 'ndvi_factor': 1.0, 'water_sensitive': False},
    'potato': {'base_yield': 25000, 'ndvi_factor': 1.1, 'water_sensitive': True},
    'onion': {'base_yield': 20000, 'ndvi_factor': 1.0, 'water_sensitive': True},
    'tomato': {'base_yield': 30000, 'ndvi_factor': 1.15, 'water_sensitive': True},
    'rubber': {'base_yield': 1850, 'ndvi_factor': 0.95, 'water_sensitive': False},
    'coconut': {'base_yield': 11000, 'ndvi_factor': 0.9, 'water_sensitive': True},
    'banana': {'base_yield': 45000, 'ndvi_factor': 1.1, 'water_sensitive': True},
    'black_pepper': {'base_yield': 1200, 'ndvi_factor': 1.0, 'water_sensitive': True},
    'cardamom': {'base_yield': 450, 'ndvi_factor': 1.0, 'water_sensitive': True},
    'coffee': {'base_yield': 1050, 'ndvi_factor': 0.95, 'water_sensitive': True},
    'tea': {'base_yield': 2200, 'ndvi_factor': 1.0, 'water_sensitive': True},
    'arecanut': {'base_yield': 2000, 'ndvi_factor': 0.95, 'water_sensitive': True},
    'tapioca': {'base_yield': 32000, 'ndvi_factor': 1.0, 'water_sensitive': False},
    'ginger': {'base_yield': 18000, 'ndvi_factor': 1.05, 'water_sensitive': True},
    'turmeric': {'base_yield': 22000, 'ndvi_factor': 1.05, 'water_sensitive': True},
    'default': {'base_yield': 3000, 'ndvi_factor': 1.0, 'water_sensitive': False},
}

# Regional average yields for comparison (kg/hectare)
REGIONAL_AVERAGES = {
    'rice': 3800,
    'wheat': 3100,
    'cotton': 1500,
    'sugarcane': 65000,
    'maize': 4200,
    'rubber': 1600,
    'coconut': 9500,
    'banana': 38000,
    'coffee': 900,
    'tea': 1950,
    'ginger': 15000,
    'turmeric': 19000,
    'default': 2500,
}


class YieldPredictionView(APIView):
    """
    GET: Returns yield prediction for a field based on NDVI and crop type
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
        
        # Get field size from polygon (approximate)
        field_area_hectares = self._calculate_field_area(field.polygon)
        
        # Attempt real NDVI from Earth Engine / MODIS; falls back to estimate.
        ndvi_data = self._get_ndvi_data(field)
        
        # Get crop model (case-insensitive)
        crop_type = field.cropType
        crop_key = (crop_type or '').strip().lower()
        model = CROP_YIELD_MODELS.get(crop_key, CROP_YIELD_MODELS['default'])
        
        # Calculate prediction
        prediction = self._calculate_yield(ndvi_data, model, field_area_hectares)
        
        # Get regional comparison
        regional_avg = REGIONAL_AVERAGES.get(crop_key, REGIONAL_AVERAGES['default'])
        
        return Response({
            'field_id': field.id,
            'field_name': field.name,
            'crop_type': crop_type,
            'field_area_hectares': round(field_area_hectares, 2),
            'method': 'rule_based_ndvi',
            'is_ml_prediction': False,
            'ndvi_source': ndvi_data.get('source', 'earth_engine'),
            'prediction': {
                'yield_per_hectare': round(prediction['yield_per_hectare']),
                'total_yield': round(prediction['total_yield']),
                'unit': 'kg',
                'confidence': prediction['confidence'],
                'range': {
                    'low': round(prediction['yield_per_hectare'] * 0.85),
                    'high': round(prediction['yield_per_hectare'] * 1.15)
                }
            },
            'ndvi': {
                'current': ndvi_data['current'],
                'trend': ndvi_data['trend'],
                'status': self._get_health_status(ndvi_data['current']),
                'time_series': ndvi_data['time_series']
            },
            'comparison': {
                'regional_average': regional_avg,
                'vs_regional': round((prediction['yield_per_hectare'] / regional_avg - 1) * 100),
                'rating': self._get_yield_rating(prediction['yield_per_hectare'], regional_avg)
            },
            'factors': prediction['factors'],
            'recommendations': self._get_recommendations(ndvi_data, model, crop_type)
        })
    
    def _calculate_field_area(self, polygon):
        """Calculate field area in hectares from GeoJSON polygon."""
        if not polygon:
            return 1.0

        try:
            if isinstance(polygon, dict) and 'coordinates' in polygon:
                coords = polygon['coordinates'][0]
                return max(0.1, calculate_area_in_hectares(coords))
        except Exception:
            pass

        return 1.0  # Default 1 hectare
    
    def _get_ndvi_data(self, field):
        """Get NDVI time series for field from Earth Engine."""
        try:
            ee_data = fetchEEData(field_instance=field)
            if 'error' not in ee_data:
                ndvi_ts = ee_data.get('ndvi_time_series', [])
                if ndvi_ts and len(ndvi_ts) >= 3:
                    time_series = [
                        {'date': entry['date'], 'ndvi': round(entry['NDVI'], 3)}
                        for entry in ndvi_ts
                        if isinstance(entry, dict) and entry.get('NDVI') is not None
                    ]

                    if time_series:
                        current = time_series[-1]['ndvi']
                        recent_avg = sum(t['ndvi'] for t in time_series[-4:]) / min(4, len(time_series))
                        older_avg = (
                            sum(t['ndvi'] for t in time_series[-8:-4]) / min(4, len(time_series[:-4]))
                            if len(time_series) >= 8 else current
                        )
                        trend = (
                            'increasing' if recent_avg > older_avg + 0.02
                            else ('decreasing' if recent_avg < older_avg - 0.02 else 'stable')
                        )
                        return {'current': round(current, 3), 'trend': trend, 'time_series': time_series, 'source': 'earth_engine'}
        except Exception as e:
            logger.warning("EE data fetch failed for yield prediction: %s", e)

        # Fallback: use deterministic estimate based on crop type
        import hashlib
        seed_str = f"{field.id}-{field.cropType}-{timezone.now().date().isoformat()}"
        seed = int(hashlib.md5(seed_str.encode()).hexdigest(), 16) % (10**8)
        base_ndvi = 0.55 + (seed % 20) / 100  # 0.55 - 0.75

        today = timezone.now().date()
        time_series = []
        for i in range(12, 0, -1):
            date = today - timedelta(weeks=i)
            variation = ((seed + i * 7) % 10 - 5) / 100  # -0.05 to 0.05
            ndvi = max(0.1, min(0.9, base_ndvi + variation))
            time_series.append({'date': date.isoformat(), 'ndvi': round(ndvi, 3)})

        current = time_series[-1]['ndvi'] if time_series else 0.5
        recent_avg = sum(t['ndvi'] for t in time_series[-4:]) / 4 if len(time_series) >= 4 else current
        older_avg = sum(t['ndvi'] for t in time_series[-8:-4]) / 4 if len(time_series) >= 8 else current
        trend = (
            'increasing' if recent_avg > older_avg + 0.02
            else ('decreasing' if recent_avg < older_avg - 0.02 else 'stable')
        )

        return {'current': round(current, 3), 'trend': trend, 'time_series': time_series, 'source': 'estimated'}
    
    def _calculate_yield(self, ndvi_data, model, field_area):
        """Calculate predicted yield based on NDVI and crop model"""
        current_ndvi = ndvi_data['current']
        base_yield = model['base_yield']
        ndvi_factor = model['ndvi_factor']
        
        # NDVI-based yield adjustment
        # Optimal NDVI is around 0.7, scale down for lower values
        ndvi_multiplier = (current_ndvi / 0.7) ** ndvi_factor
        ndvi_multiplier = max(0.3, min(1.3, ndvi_multiplier))  # Clamp
        
        # Trend adjustment
        trend_factor = 1.0
        if ndvi_data['trend'] == 'increasing':
            trend_factor = 1.05
        elif ndvi_data['trend'] == 'decreasing':
            trend_factor = 0.95
        
        # Calculate final yield
        yield_per_hectare = base_yield * ndvi_multiplier * trend_factor
        total_yield = yield_per_hectare * field_area
        
        # Confidence based on NDVI stability and data availability
        confidence = min(85, 50 + int(current_ndvi * 40))
        
        return {
            'yield_per_hectare': yield_per_hectare,
            'total_yield': total_yield,
            'confidence': confidence,
            'factors': {
                'ndvi_impact': round((ndvi_multiplier - 1) * 100),
                'trend_impact': round((trend_factor - 1) * 100),
                'base_yield': base_yield
            }
        }
    
    def _get_health_status(self, ndvi):
        """Get crop health status from NDVI"""
        if ndvi >= 0.7:
            return {'status': 'Excellent', 'color': 'green', 'icon': '🌿'}
        elif ndvi >= 0.5:
            return {'status': 'Good', 'color': 'lime', 'icon': '🌱'}
        elif ndvi >= 0.3:
            return {'status': 'Moderate', 'color': 'yellow', 'icon': '🌾'}
        else:
            return {'status': 'Poor', 'color': 'red', 'icon': '⚠️'}
    
    def _get_yield_rating(self, predicted, regional_avg):
        """Rate yield vs regional average"""
        ratio = predicted / regional_avg
        if ratio >= 1.2:
            return {'rating': 'Excellent', 'stars': 5}
        elif ratio >= 1.1:
            return {'rating': 'Above Average', 'stars': 4}
        elif ratio >= 0.9:
            return {'rating': 'Average', 'stars': 3}
        elif ratio >= 0.75:
            return {'rating': 'Below Average', 'stars': 2}
        else:
            return {'rating': 'Poor', 'stars': 1}
    
    def _get_recommendations(self, ndvi_data, model, crop_type):
        """Generate recommendations based on prediction factors"""
        recommendations = []
        
        if ndvi_data['current'] < 0.5:
            recommendations.append({
                'type': 'warning',
                'icon': '⚠️',
                'text': 'NDVI indicates crop stress. Check for pest/disease or nutrient deficiency.'
            })
        
        if ndvi_data['trend'] == 'decreasing':
            recommendations.append({
                'type': 'action',
                'icon': '📉',
                'text': 'Vegetation health decreasing. Consider soil testing and foliar spray.'
            })
        
        if model.get('water_sensitive') and ndvi_data['current'] < 0.6:
            recommendations.append({
                'type': 'irrigation',
                'icon': '💧',
                'text': f'{crop_type} is water-sensitive. Ensure adequate irrigation.'
            })
        
        if ndvi_data['current'] >= 0.7:
            recommendations.append({
                'type': 'positive',
                'icon': '✅',
                'text': 'Excellent crop health! Continue current management practices.'
            })
        
        return recommendations
