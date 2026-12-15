import hashlib
import hmac
import logging

import requests
from django.core.cache import cache
from drf_yasg.utils import swagger_auto_schema
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

import config
from . import max_bot


logger = logging.getLogger(__name__)


def start_event(update):
    if not isinstance(update, dict):
        return None
    kind = update.get('update_type')
    if kind == 'bot_started':
        user = update.get('user')
        event_id = update.get('timestamp')
    elif kind == 'message_created':
        message = update.get('message')
        if not isinstance(message, dict):
            return None
        body = message.get('body')
        recipient = message.get('recipient', {})
        if not isinstance(recipient, dict) or recipient.get('chat_type', 'dialog') != 'dialog':
            return None
        if not isinstance(body, dict) or str(body.get('text')).split(maxsplit=1)[:1] != ['/start']:
            return None
        user = message.get('sender')
        event_id = body.get('mid') or update.get('timestamp')
    else:
        return None
    if not isinstance(user, dict) or user.get('is_bot'):
        return None
    user_id = user.get('user_id')
    if type(user_id) is not int or user_id <= 0:
        return None
    key = hashlib.sha256(f'{kind}:{user_id}:{event_id}'.encode()).hexdigest()
    return user_id, f'max-start:{key}' if event_id else None


class MaxWebhookAPIView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    parser_classes = [JSONParser]

    @swagger_auto_schema(auto_schema=None)
    def post(self, request):
        if not config.MAX_BOT:
            return Response(status=503)
        secret = request.headers.get('X-Max-Bot-Api-Secret', '')
        if not hmac.compare_digest(secret.encode(), max_bot.webhook_secret().encode()):
            return Response(status=403)
        event = start_event(request.data)
        if event:
            user_id, key = event
            if key and not cache.add(key, True, timeout=3600):
                return Response(status=200)
            try:
                max_bot.send_welcome(user_id)
            except (requests.RequestException, ValueError) as exc:
                if key:
                    cache.delete(key)
                logger.warning('MAX welcome failed (%s)', type(exc).__name__)
                return Response(status=502)
        return Response(status=200)
