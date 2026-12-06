import logging
import sys
from threading import Lock

import cv2
import numpy as np
from insightface.app import FaceAnalysis

logger = logging.getLogger(__name__)


def _log_insightface_output(*values, sep=' ', **kwargs):
    try:
        logger.debug('%s', (sep or ' ').join(map(str, values)))
    except OSError:
        # Diagnostics must not abort model initialization when a log stream fails.
        pass


def configure_insightface_logging():
    # Legacy InsightFace prints from these modules. Scope the override to its
    # diagnostics so other Django requests keep their normal output streams.
    for name in (
        'insightface.app.face_analysis',
        'insightface.model_zoo.model_zoo',
        'insightface.model_zoo.inswapper',
        'insightface.utils.storage',
        'insightface.utils.download',
    ):
        module = sys.modules.get(name)
        if module is not None:
            module.print = _log_insightface_output


class InsightFaceSingleton:
    _app = None
    _lock = Lock()

    @classmethod
    def get_app(cls):
        with cls._lock:
            if cls._app is None:
                configure_insightface_logging()
                app = FaceAnalysis(name='buffalo_l', providers=['CPUExecutionProvider'])
                app.prepare(ctx_id=-1, det_size=(640, 640))
                cls._app = app
            return cls._app


def validate_user_avatar(image_file):
    """
    Проверяет загруженный файл изображения на пригодность для генерации.
    """
    try:
        # Получаем единственный экземпляр модели
        app = InsightFaceSingleton.get_app()

        # Читаем байты из Django InMemoryUploadedFile / TemporaryUploadedFile
        image_bytes = image_file.read()
        image_file.seek(0)  # Сбрасываем указатель файла назад

        # Преобразуем в формат OpenCV (BGR)
        nparr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        if img is None:
            return False, "Не удалось прочитать файл как изображение."

        # Детектируем лица
        faces = app.get(img)

        # 1. Проверка на наличие
        if len(faces) == 0:
            return False, "На фото не найдено лицо. Загрузите четкое селфи."

        # 2. Проверка на количество
        if len(faces) > 1:
            return False, "На фото найдено несколько лиц. Загрузите фото, где вы один(одна)."

        # 3. Проверка уверенности детектирования
        face = faces[0]
        if face.det_score < 0.6:
            return False, "Лицо распознано неуверенно. Попробуйте сделать фото при хорошем освещении."

        return True, None

    except Exception:
        logger.exception('Could not validate a profile photo')
        return False, 'Не удалось проверить фото. Попробуйте загрузить его ещё раз.'
