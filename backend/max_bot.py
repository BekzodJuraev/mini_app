import hashlib
import hmac
import json
from time import sleep
from urllib.parse import parse_qsl, urlsplit

import requests
from django.utils import timezone

import config


MAX_API_URL = 'https://platform-api2.max.ru'
MAX_API_TIMEOUT = (5, 15)
MAX_INIT_DATA_LIFETIME_SECONDS = 3600


def verified_max_id(init_data, bot_token):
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

    age = int(timezone.now().timestamp()) - int(fields['auth_date'])
    if not -60 <= age <= MAX_INIT_DATA_LIFETIME_SECONDS:
        raise ValueError('Expired MAX launch data.')
    user_data = json.loads(fields['user'])
    max_id = user_data.get('id') if isinstance(user_data, dict) else None
    if type(max_id) is not int or not 0 < max_id < 2**63:
        raise ValueError('Invalid MAX user ID.')
    return max_id


def _post(path, **kwargs):
    return requests.post(
        MAX_API_URL + path,
        headers={'Authorization': config.MAX_BOT},
        timeout=MAX_API_TIMEOUT,
        allow_redirects=False,
        **kwargs,
    )


def _check_response(response):
    response.raise_for_status()
    if not 200 <= response.status_code < 300:
        raise ValueError('Unexpected response from MAX Bot API.')


def send_message(max_id, text):
    _check_response(_post('/messages', params={'user_id': max_id}, json={'text': text, 'format': 'markdown'}))


def send_pdf(max_id, contents, filename, caption):
    upload = _post('/uploads', params={'type': 'file'})
    _check_response(upload)
    upload_url = upload.json()['url']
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
    token = response.json()['token']
    body = {'text': caption, 'attachments': [{'type': 'file', 'payload': {'token': token}}]}

    for delay in (0, 0.5, 1, 2):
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
