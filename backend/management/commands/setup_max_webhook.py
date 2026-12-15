from urllib.parse import urlsplit

import requests
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse

import config
from backend import max_bot


class Command(BaseCommand):
    help = 'Подключить события MAX к публичному HTTPS-адресу бэкенда MedAvatar.'

    def add_arguments(self, parser):
        parser.add_argument('base_url', help='Пример https://api.example.com')

    def handle(self, *args, **options):
        if not config.MAX_BOT:
            raise CommandError('Укажите токен MAX_BOT.')
        base = options['base_url'].rstrip('/')
        parts = urlsplit(base)
        if (parts.scheme != 'https' or not parts.hostname or parts.username or parts.password
                or parts.query or parts.fragment or parts.path):
            raise CommandError('Укажите HTTPS-адрес сервера без пути и параметров.')
        url = base + reverse('max-webhook')
        try:
            max_bot.subscribe_webhook(url)
        except (requests.RequestException, ValueError) as exc:
            raise CommandError(f'Не удалось подключить webhook MAX ({type(exc).__name__}).') from None
        self.stdout.write(self.style.SUCCESS(f'Webhook MAX подключён к {url}'))
