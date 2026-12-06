"""
Soil Advice API - AI-powered fertilizer and soil management recommendations.
Uses Gemini to provide personalized advice based on soil test values.
"""
import os
import json
import logging
import google.generativeai as genai
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from config.throttling import GeminiChatThrottle

logger = logging.getLogger(__name__)


def _rule_based_soil_advice(nitrogen: float, phosphorus: float, potassium: float, ph: float, crop: str) -> dict:
    """Generate agronomic NPK + pH recommendations when Gemini API key is not configured."""
    recs = []
    issues = 0

    if nitrogen < 50:
        issues += 1
        recs.append(f"Nitrogen is low ({nitrogen} kg/ha). Apply Urea (46% N) or ammonium sulfate in 2-3 split doses, or incorporate compost/vermicompost.")
    elif nitrogen > 250:
        recs.append(f"Nitrogen is high ({nitrogen} kg/ha). Reduce nitrogenous fertilizer to prevent excessive vegetative growth and lodging.")
    else:
        recs.append(f"Nitrogen level ({nitrogen} kg/ha) is balanced for {crop}. Maintain with standard basal + top-dressing schedule.")

    if phosphorus < 25:
        issues += 1
        recs.append(f"Phosphorus is low ({phosphorus} kg/ha). Incorporate DAP (18-46-0) or Single Super Phosphate (SSP) near the root zone at sowing.")
    elif phosphorus > 120:
        recs.append(f"Phosphorus level ({phosphorus} kg/ha) is abundant. Skip extra phosphatic fertilizers this season.")
    else:
        recs.append(f"Phosphorus level ({phosphorus} kg/ha) is adequate for root development and flowering.")

    if potassium < 40:
        issues += 1
        recs.append(f"Potassium is low ({potassium} kg/ha). Apply Muriate of Potash (MOP) or wood ash to improve drought and disease resilience.")
    elif potassium > 250:
        recs.append(f"Potassium level ({potassium} kg/ha) is high. No supplemental potash is needed right now.")
    else:
        recs.append(f"Potassium level ({potassium} kg/ha) is in a healthy range for {crop}.")

    caution = None
    if ph < 5.5:
        issues += 1
        recs.append(f"Soil is acidic (pH {ph}). Apply agricultural lime (CaCO3) 2-3 weeks before sowing to raise pH toward 6.2-6.8.")
        caution = "Acidic soil reduces phosphorus and molybdenum availability; avoid ammonium-heavy fertilizers until pH is corrected."
    elif ph > 7.8:
        issues += 1
        recs.append(f"Soil is alkaline (pH {ph}). Apply agricultural gypsum or elemental sulfur along with organic matter to improve nutrient uptake.")
        caution = "High soil pH can lock out micronutrients like iron and zinc; consider foliar micronutrient sprays if yellowing appears."

    if issues == 0:
        overall_status = "Good"
    elif issues <= 2:
        overall_status = "Moderate"
    else:
        overall_status = "Poor"

    fert_parts = []
    if nitrogen < 50:
        fert_parts.append("Urea (50-65 kg/ha)")
    if phosphorus < 25:
        fert_parts.append("DAP (40-50 kg/ha)")
    if potassium < 40:
        fert_parts.append("MOP (30-40 kg/ha)")
    fertilizer_suggestion = (
        " + ".join(fert_parts)
        if fert_parts
        else f"Balanced maintenance NPK 19:19:19 (25-30 kg/ha) + organic compost for {crop}"
    )

    return {
        "overall_status": overall_status,
        "recommendations": recs,
        "fertilizer_suggestion": fertilizer_suggestion,
        "timing": "Apply phosphorus/potash and 50% nitrogen as basal dose at planting; remaining nitrogen in 1-2 split top-dressings after irrigation.",
        "caution": caution,
        "source": "agronomic-rule-engine",
    }


class SoilAdviceView(APIView):
    """
    POST /field/soil-advice
    Body: { "N": 80, "P": 40, "K": 60, "pH": 6.5, "crop": "rice" (optional) }
    Returns AI-generated or agronomic rule-based soil management recommendations.
    """
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [GeminiChatThrottle]

    def post(self, request):
        data = request.data
        
        # Extract soil parameters
        try:
            nitrogen = float(data.get('N', 0))
            phosphorus = float(data.get('P', 0))
            potassium = float(data.get('K', 0))
            ph = float(data.get('pH', 7.0))
            crop = data.get('crop', 'general crops')
        except (ValueError, TypeError):
            return Response(
                {'error': 'Invalid soil values. N, P, K, pH must be numbers.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Validate ranges
        if not (0 <= nitrogen <= 1000):
            return Response({'error': 'N must be between 0 and 1000 kg/ha'}, status=status.HTTP_400_BAD_REQUEST)
        if not (0 <= phosphorus <= 500):
            return Response({'error': 'P must be between 0 and 500 kg/ha'}, status=status.HTTP_400_BAD_REQUEST)
        if not (0 <= potassium <= 1000):
            return Response({'error': 'K must be between 0 and 1000 kg/ha'}, status=status.HTTP_400_BAD_REQUEST)
        if not (0 <= ph <= 14):
            return Response({'error': 'pH must be between 0 and 14'}, status=status.HTTP_400_BAD_REQUEST)
        if isinstance(crop, str) and len(crop) > 100:
            return Response({'error': 'Crop name too long'}, status=status.HTTP_400_BAD_REQUEST)

        api_key = os.environ.get('GEMINI_API_KEY', '').strip()
        if not api_key:
            advice_data = _rule_based_soil_advice(nitrogen, phosphorus, potassium, ph, crop)
            return Response({
                'success': True,
                'soil_values': {
                    'N': nitrogen,
                    'P': phosphorus,
                    'K': potassium,
                    'pH': ph
                },
                'crop': crop,
                'advice': advice_data
            })

        # Build prompt for Gemini
        prompt = f"""You are an expert agricultural soil scientist. 
Based on the following soil test results, provide specific, actionable fertilizer and soil management recommendations.

Soil Test Results:
- Nitrogen (N): {nitrogen} kg/ha
- Phosphorus (P): {phosphorus} kg/ha  
- Potassium (K): {potassium} kg/ha
- Soil pH: {ph}
- Target Crop: {crop}

Provide your response in the following JSON format:
{{
    "overall_status": "Good/Moderate/Poor",
    "recommendations": [
        "First specific recommendation...",
        "Second specific recommendation...",
        "Third specific recommendation..."
    ],
    "fertilizer_suggestion": "Specific NPK ratio or fertilizer type to apply",
    "timing": "When to apply amendments",
    "caution": "Any warnings or things to avoid (or null if none)"
}}

Be practical and region-agnostic. Focus on actionable steps the farmer can take."""

        try:
            genai.configure(api_key=api_key, transport='rest')
            model_name = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
            if model_name == "gemini-3.5-flash":
                model_name = "gemini-3.5-flash-lite"

            model = genai.GenerativeModel(
                model_name=model_name,
                generation_config={
                    "response_mime_type": "application/json"
                }
            )
            
            response = model.generate_content(prompt, request_options={"timeout": 15})
            
            advice_data = json.loads(response.text)
            
            return Response({
                'success': True,
                'soil_values': {
                    'N': nitrogen,
                    'P': phosphorus,
                    'K': potassium,
                    'pH': ph
                },
                'crop': crop,
                'advice': advice_data
            })

        except json.JSONDecodeError as e:
            logger.warning("Gemini returned non-JSON response: %s", response.text)
            # Fallback: return the raw text
            return Response({
                'success': True,
                'soil_values': {
                    'N': nitrogen,
                    'P': phosphorus,
                    'K': potassium,
                    'pH': ph
                },
                'crop': crop,
                'advice': {
                    'overall_status': 'Analysis Complete',
                    'recommendations': [response.text],
                    'fertilizer_suggestion': None,
                    'timing': None,
                    'caution': None
                }
            })
        except Exception as e:
            logger.warning("Gemini Soil Advice Error (%s), using agronomic fallback.", e)
            advice_data = _rule_based_soil_advice(nitrogen, phosphorus, potassium, ph, crop)
            return Response({
                'success': True,
                'soil_values': {
                    'N': nitrogen,
                    'P': phosphorus,
                    'K': potassium,
                    'pH': ph
                },
                'crop': crop,
                'advice': advice_data
            })
