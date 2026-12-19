import hashlib
import hmac
import json
import logging
import re
from pathlib import Path
from time import sleep
from urllib.parse import parse_qsl, urlsplit

import requests
from django.core.cache import cache
from django.utils import timezone

import config


MAX_API_URL = 'https://platform-api2.max.ru'
MAX_API_TIMEOUT = (5, 15)
MAX_INIT_DATA_LIFETIME_SECONDS = 3600
# MAX uses Russian Trusted Root CA. Scope this trust anchor to the MAX Bot API.
MAX_CA = str(Path(__file__).with_name('certs') / 'russian_trusted_root_ca.pem')
logger = logging.getLogger(__name__)


def verified_webapp_id(init_data, bot_token, *, password_verified_max_id=None):
    """Validate signed Telegram/MAX WebApp data using only the selected platform's bot token."""
    pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True, errors='strict', max_num_fields=32)
    fields = dict(pairs)
    if len(pairs) != len(fields):
        raise ValueError('Duplicate MAX launch parameters.')
    provided_hash = fields.pop('hash', '')
    signed_data = '\n'.join(f'{key}={value}' for key, value in sorted(fields.items()))
    secret = hmac.digest(b'WebAppData', bot_token.encode(), 'sha256')
    expected_hash = hmac.new(secret, signed_data.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected_hash.encode(), provided_hash.encode()):
        raise ValueError('Invalid MAX launch data signature.')

    user_data = json.loads(fields['user'])
    max_id = user_data.get('id') if isinstance(user_data, dict) else None
    if type(max_id) is not int or not 0 < max_id < 2**63:
        raise ValueError('Invalid MAX user ID.')
    # A running WebApp keeps its original auth_date across logout. Only a successful
    # password check for this existing binding may reuse an older signed launch.
    auth_date = int(fields['auth_date'])
    age = int(timezone.now().timestamp()) - auth_date
    if auth_date <= 0 or age < -60 or (age > MAX_INIT_DATA_LIFETIME_SECONDS and max_id != password_verified_max_id):
        raise ValueError('Expired MAX launch data.')
    return max_id


verified_max_id = verified_webapp_id


def _post(path, *, timeout=MAX_API_TIMEOUT, **kwargs):
    return requests.post(
        MAX_API_URL + path,
        headers={'Authorization': config.MAX_BOT},
        verify=MAX_CA,
        timeout=timeout,
        allow_redirects=False,
        **kwargs,
    )


def _check_response(response):
    response.raise_for_status()
    if not 200 <= response.status_code < 300:
        raise ValueError('Unexpected response from MAX Bot API.')


def send_message(max_id, text):
    _check_response(_post('/messages', params={'user_id': max_id}, json={'text': text, 'format': 'markdown'}))


def webhook_secret():
    return hmac.new(config.MAX_BOT.encode(), b'medavatar-max-webhook-v1', 'sha256').hexdigest()


def bot_identity():
    """Use the bot that owns the token, even when test and production bots differ."""
    if not config.MAX_BOT:
        raise ValueError('MAX_BOT is missing')
    key = 'max-bot-identity:' + hashlib.sha256(config.MAX_BOT.encode()).hexdigest()
    cached = cache.get(key)
    if cached:
        return cached
    response = requests.get(
        MAX_API_URL + '/me', headers={'Authorization': config.MAX_BOT},
        timeout=(2, 4), verify=MAX_CA, allow_redirects=False,
    )
    _check_response(response)
    info = response.json()
    if not isinstance(info, dict) or info.get('is_bot') is not True:
        raise ValueError('Invalid MAX bot identity')
    username, bot_id = info.get('username'), info.get('user_id')
    if not isinstance(username, str) or not re.fullmatch(r'[A-Za-z0-9_]+', username):
        raise ValueError('Invalid MAX bot username')
    if type(bot_id) is not int or bot_id <= 0:
        raise ValueError('Invalid MAX bot ID')
    cache.set(key, (username, bot_id), timeout=3600)
    return username, bot_id


def subscribe_webhook(url):
    response = _post('/subscriptions', json={
        'url': url, 'update_types': ['bot_started', 'message_created'], 'secret': webhook_secret(),
    })
    _check_response(response)
    if response.json().get('success') is not True:
        raise ValueError('MAX rejected the webhook subscription.')


def send_welcome(max_id):
    greeting = 'Добро пожаловать! Нажмите на кнопку ниже для открытия Web App.'
    try:
        username, bot_id = bot_identity()
    except (requests.RequestException, ValueError) as exc:
        logger.warning('MAX bot identity unavailable (%s)', type(exc).__name__)
        send_message(max_id, 'Добро пожаловать в MedAvatar! Нажмите «Открыть» в чате с ботом.')
        return
    body = {
        'text': greeting,
        'attachments': [{
            'type': 'inline_keyboard',
            'payload': {'buttons': [[{
                'type': 'open_app', 'text': 'Открыть Web App',
                'web_app': username, 'contact_id': bot_id,
            }]]},
        }],
    }
    # Leave time for a plain link within the webhook delivery window.
    response = _post('/messages', params={'user_id': max_id}, json=body, timeout=(3, 7))
    if response.status_code in (400, 422):
        # The keyboard was rejected. Never retry an ambiguous send (e.g. a timeout).
        logger.warning('MAX rejected welcome with keyboard (HTTP %s)', response.status_code)
        text = f'Добро пожаловать в MedAvatar!\nОткрыть приложение https://max.ru/{username}?startapp=start'
        response = _post('/messages', params={'user_id': max_id}, json={'text': text}, timeout=(3, 7))
    _check_response(response)


def send_pdf(max_id, contents, filename, caption):
    upload = _post('/uploads', params={'type': 'file'})
    _check_response(upload)
    ticket = upload.json()
    upload_url = ticket['url']
    target = urlsplit(upload_url)
    if target.scheme != 'https' or not target.hostname or target.username or target.password:
        raise ValueError('Invalid MAX attachment upload URL.')
    response = requests.post(
        upload_url,
        files={'data': (filename, contents, 'application/pdf')},
        timeout=(5, 30),
        allow_redirects=False,
    )
    _check_response(response)
    token = ticket.get('token') or response.json()['token']
    body = {'text': caption, 'attachments': [{'type': 'file', 'payload': {'token': token}}]}

    for delay in (0, 0.5, 1, 2, 4, 8):
        if delay:
            sleep(delay)
        response = _post('/messages', params={'user_id': max_id}, json=body)
        if 400 <= response.status_code < 500:
            try:
                pending = response.json().get('code') == 'attachment.not.ready'
            except (ValueError, AttributeError):
                pending = False
            if pending:
                continue
        _check_response(response)
        return
    _check_response(response)
