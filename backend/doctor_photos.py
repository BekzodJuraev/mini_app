"""Small, reusable previews for the doctor's portrait in API responses."""
import hashlib
import logging
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)


def doctor_photo_url(doctor, request=None):
    photo = doctor.photo
    if not photo:
        return None
    storage = photo.storage
    try:
        stamp = storage.get_modified_time(photo.name).isoformat()
        version = hashlib.sha256(f'{photo.name}:{stamp}'.encode()).hexdigest()[:24]
        name = f'doctors/previews/{doctor.pk}-{version}-384.webp'
        if not storage.exists(name):
            with storage.open(photo.name, 'rb') as source, Image.open(source) as image:
                image.thumbnail((384, 384), Image.Resampling.LANCZOS)
                preview = ImageOps.exif_transpose(image)
                buffer = BytesIO()
                preview.save(buffer, 'WEBP', quality=80)
            saved = storage.save(name, ContentFile(buffer.getvalue()))
            if saved != name and storage.exists(name):
                # Another request generated the same version first.
                storage.delete(saved)
            else:
                name = saved
        url = storage.url(name)
    except (OSError, ValueError, KeyError, NotImplementedError, Image.DecompressionBombError):
        logger.warning('Could not create thumbnail for doctor %s', doctor.pk)
        url = photo.url
    return request.build_absolute_uri(url) if request else url
