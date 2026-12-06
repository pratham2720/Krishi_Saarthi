import os
import google.generativeai as genai
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status, permissions
from django.conf import settings
from .models import ChatSession, ChatMessage
from .serializers import ChatSessionSerializer
from config.throttling import GeminiChatThrottle
import uuid
import logging

logger = logging.getLogger(__name__)

# Configure Gemini once at module level (REST transport avoids gRPC hangs in cloud workers)
_gemini_api_key = os.environ.get('GEMINI_API_KEY')
if _gemini_api_key:
    genai.configure(api_key=_gemini_api_key, transport='rest')

# Maximum messages to keep in context window
MAX_CONTEXT_MESSAGES = 20
# Maximum question length (characters)
MAX_QUESTION_LENGTH = 4000
MAX_SESSIONS_PER_USER = 50


class ChatView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [GeminiChatThrottle]

    def _build_field_context(self, user):
        """Gather live field and Open-Meteo weather context for the user."""
        try:
            from field.models import FieldData
            from field.services.weather_service import get_polygon_centroid, fetch_open_meteo_weather

            field = FieldData.objects.filter(user=user).order_by('-created_at').first()
            if not field:
                return None, None
            centroid = get_polygon_centroid(field.polygon)
            weather = None
            if centroid:
                try:
                    weather = fetch_open_meteo_weather(centroid[1], centroid[0])
                except Exception:
                    weather = None
            return field, weather
        except Exception:
            return None, None

    def _local_farm_reply(self, question: str, user) -> str:
        """Provide context-aware farm advice using live weather and field data when Gemini key is unset."""
        q = question.lower()
        field, weather = self._build_field_context(user)
        field_name = field.name if field else "your field"
        crop = field.cropType if field else "your crop"
        loc_name = (weather or {}).get("location", {}).get("location_name") if weather else None

        if any(w in q for w in ("weather", "rain", "temp", "forecast", "humidity", "wind", "मौसम")):
            if weather:
                cur = weather["current"]
                daily = (weather.get("daily_forecast") or [{}])[0]
                rain_ch = daily.get("rain_chance", 0)
                return (
                    f"Live weather for {field_name}"
                    f"{f' ({loc_name})' if loc_name else ''}: "
                    f"{cur['main']['temp']}°C, {cur['weather'][0]['description']}, "
                    f"humidity {cur['main']['humidity']}%, wind {cur['wind'].get('speed_kmh', 0)} km/h. "
                    f"Today's forecast ranges {daily.get('temp_min')}°C–{daily.get('temp_max')}°C "
                    f"with a {rain_ch}% chance of rain."
                )
            return "Save a field boundary in My Field so I can fetch live local weather and forecasts for your coordinates."

        if any(w in q for w in ("water", "irrigat", "moisture", "awd", "सिंचाई")):
            if weather:
                daily = (weather.get("daily_forecast") or [{}])[0]
                soil = weather.get("soil") or {}
                rain_ch = daily.get("rain_chance", 0)
                et0 = daily.get("et0_mm")
                sm = soil.get("moisture_0_1cm")
                if rain_ch >= 60:
                    return (
                        f"Rain is likely today ({rain_ch}% chance, ~{daily.get('rain_mm', 0)} mm) at {field_name}. "
                        f"Hold off on irrigating {crop} and check your Smart Irrigation tab after rainfall."
                    )
                return (
                    f"For {crop} at {field_name}: today's rain chance is {rain_ch}%"
                    f"{f', soil moisture is {sm:.2f} m³/m³' if sm is not None else ''}"
                    f"{f', and reference evapotranspiration (ET₀) is {et0} mm' if et0 is not None else ''}. "
                    f"Check the Irrigation tab for your 7-day schedule."
                )
            return f"Open the Irrigation tab for a 7-day weather-based irrigation schedule for {field_name}."

        if any(w in q for w in ("soil", "fertiliz", "npk", "urea", "ph", "मिट्टी", "खाद")):
            return (
                f"For {crop}, enter your soil N, P, K, and pH in Field Report -> Soil Nutrients to get tailored NPK fertilizer ratios and timing. "
                f"In general, apply phosphorus and potash as a basal dose and split nitrogen into 2-3 applications."
            )

        if any(w in q for w in ("price", "mandi", "market", "sell", "msp", "भाव", "मंडी")):
            return (
                "Check Market Prices and Price Forecast for live APMC mandi rates, Government MSP benchmarks, and seasonal price trends. "
                "Comparing nearby mandis before selling helps maximize returns."
            )

        if any(w in q for w in ("scheme", "subsidy", "loan", "insurance", "pmfby", "kisan", "योजना")):
            return (
                "Visit Govt Schemes to check eligibility for PM-KISAN (₹6,000/year), PMFBY crop insurance, Kisan Credit Card (4% interest), and Micro Irrigation subsidies."
            )

        if any(w in q for w in ("rotat", "next crop", "season", "बुवाई")):
            return (
                f"Visit Crop Rotation to see soil-restoring crop sequences after {crop}, including nitrogen-fixing legumes like pulses or groundnut."
            )

        return (
            f"I can help with live weather for {field_name}, irrigation scheduling for {crop}, soil NPK recommendations, market prices, crop rotation, and government schemes. "
            f"Ask me about any of these, or add a GEMINI_API_KEY in backend/.env for open-ended AI chat."
        )

    def post(self, request):
        question = request.data.get('question', '').strip()
        session_id = request.data.get('sessionId')
        clear_history = request.data.get('clearHistory', False)

        if not question:
            return Response({'error': 'Missing question'}, status=status.HTTP_400_BAD_REQUEST)

        if len(question) > MAX_QUESTION_LENGTH:
            return Response(
                {'error': f'Question too long. Maximum {MAX_QUESTION_LENGTH} characters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Get or Create Session — always scoped to the requesting user
        if not session_id:
            session_count = ChatSession.objects.filter(user=request.user).count()
            if session_count >= MAX_SESSIONS_PER_USER:
                oldest = ChatSession.objects.filter(user=request.user).order_by('created_at').first()
                if oldest:
                    oldest.delete()
            session_id = f"session_{uuid.uuid4().hex[:16]}"

        session, created = ChatSession.objects.get_or_create(
            session_id=session_id,
            defaults={'user': request.user}
        )

        # Ensure session belongs to this user (prevents IDOR)
        if session.user and session.user != request.user:
            return Response({'error': 'Session not found'}, status=status.HTTP_404_NOT_FOUND)

        # Backfill user on legacy sessions that have user=None
        if session.user is None:
            session.user = request.user
            session.save(update_fields=['user'])

        # Clear history if requested
        if clear_history:
            session.messages.all().delete()

        # Check Gemini API key — fall back to local farm advisory when unset
        api_key = (_gemini_api_key or os.environ.get('GEMINI_API_KEY') or '').strip()
        if not api_key:
            reply_text = self._local_farm_reply(question, request.user)
            ChatMessage.objects.create(session=session, role='user', text=question)
            ChatMessage.objects.create(session=session, role='model', text=reply_text)
            return Response({
                'reply': reply_text,
                'response': reply_text,
                'sessionId': session.session_id,
                'source': 'local-advisory',
            })

        genai.configure(api_key=api_key, transport='rest')

        # Build History for Gemini
        db_history = list(
            ChatMessage.objects.filter(session=session)
            .order_by('-timestamp')[:MAX_CONTEXT_MESSAGES]
        )
        db_history.reverse()

        chat_history = []
        for msg in db_history:
            chat_history.append({
                "role": "model" if msg.role == "model" else "user",
                "parts": [msg.text],
            })

        # Inject field & live weather context when available
        field, weather = self._build_field_context(request.user)
        context_lines = []
        if field:
            context_lines.append(f"Farmer's active field: {field.name}, crop: {field.cropType}.")
        if weather:
            cur = weather["current"]
            context_lines.append(
                f"Location: {weather.get('location', {}).get('location_name', 'Unknown')}. "
                f"Live weather: {cur['main']['temp']}°C, {cur['weather'][0]['description']}, "
                f"humidity {cur['main']['humidity']}%."
            )
        context_block = ("\nFarmer context:\n" + " ".join(context_lines)) if context_lines else ""

        # System Instruction
        system_instruction = f"""You are an agricultural assistant chatbot helping farmers and professionals.
Core expertise: crop management, fertilizers, plant disease and pest control, soil health, irrigation, seasonal guidance, weather impact, market prices, carbon credits, and sustainable practices.
Guidelines:
Always reply in the language of the user.
Give clear, practical, and concise advice (2 to 4 sentences).
Avoid jargon; keep explanations simple.
Emphasize safety and sustainable methods.
For market prices, note variation by region and time.
Ask for location details if conditions differ by region.
Redirect politely if asked about non-agriculture topics.
Goal: Improve farm productivity, sustainability, and farmer success with actionable guidance.{context_block}"""

        primary_model = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
        # Avoid slow/quota-throttled heavy defaults if still configured in env
        if primary_model == "gemini-3.5-flash":
            candidate_models = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]
        else:
            candidate_models = list(dict.fromkeys([primary_model, "gemini-3.5-flash-lite", "gemini-flash-lite-latest"]))

        last_err = None
        for model_name in candidate_models:
            try:
                model = genai.GenerativeModel(
                    model_name=model_name,
                    system_instruction=system_instruction
                )

                chat = model.start_chat(history=chat_history)
                response = chat.send_message(question, request_options={"timeout": 15})

                reply_text = response.text

                # Save Messages to DB
                ChatMessage.objects.create(session=session, role='user', text=question)
                ChatMessage.objects.create(session=session, role='model', text=reply_text)

                return Response({
                    'reply': reply_text,
                    'response': reply_text,
                    'sessionId': session.session_id,
                    'conversationLength': len(db_history) + 2,
                    'model': model_name,
                })
            except Exception as e:
                last_err = e
                logger.warning("Gemini model %s failed (%s); trying next fallback.", model_name, e)

        logger.warning("All Gemini models failed (%s), falling back to local advisory.", last_err)
        reply_text = self._local_farm_reply(question, request.user)
        ChatMessage.objects.create(session=session, role='user', text=question)
        ChatMessage.objects.create(session=session, role='model', text=reply_text)
        return Response({
            'reply': reply_text,
            'response': reply_text,
            'sessionId': session.session_id,
            'source': 'local-advisory',
        })

class ChatHistoryView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, session_id):
        try:
            session = ChatSession.objects.get(session_id=session_id, user=request.user)
            serializer = ChatSessionSerializer(session)
            return Response(serializer.data)
        except ChatSession.DoesNotExist:
            return Response({'error': 'Session not found'}, status=status.HTTP_404_NOT_FOUND)

    def delete(self, request, session_id):
        try:
            session = ChatSession.objects.get(session_id=session_id, user=request.user)
            session.delete()
            return Response({'message': 'Conversation history cleared'})
        except ChatSession.DoesNotExist:
            return Response({'error': 'Session not found'}, status=status.HTTP_404_NOT_FOUND)
