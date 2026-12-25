import logging
import sys
from threading import Lock

import cv2
import numpy as np
from insightface.app import FaceAnalysis

logger = logging.getLogger(__name__)

MIN_FACE_SCORE = 0.6
# Compare bounding-box areas so the rule is independent of image resolution.
MIN_SECONDARY_AREA_RATIO = 0.20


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


def _face_area(face):
    x1, y1, x2, y2 = face.bbox
    return max(0, x2 - x1) * max(0, y2 - y1)


def select_avatar_face(faces):
    """Use the same foreground face for upload validation and generation."""
    if not faces:
        return None, "На фото не найдено лицо. Загрузите четкое селфи."

    reliable = sorted(
        (face for face in faces if face.det_score >= MIN_FACE_SCORE and _face_area(face) > 0),
        key=_face_area, reverse=True,
    )
    # If the main face is unclear, do not use a small portrait behind it.
    if not reliable or _face_area(reliable[0]) < MIN_SECONDARY_AREA_RATIO * max(map(_face_area, faces)):
        return None, "Лицо распознано неуверенно. Попробуйте сделать фото при хорошем освещении."

    if len(reliable) > 1 and _face_area(reliable[1]) >= MIN_SECONDARY_AREA_RATIO * _face_area(reliable[0]):
        return None, "На фото распознано несколько лиц. Выберите фото, где крупно видно только ваше лицо."
    return reliable[0], None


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

        face, error = select_avatar_face(app.get(img))
        return face is not None, error

    except Exception:
        logger.exception('Could not validate a profile photo')
        return False, 'Не удалось проверить фото. Попробуйте загрузить его ещё раз.'
