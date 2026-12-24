"""Local OCR with bundled Cyrillic models. No document leaves this computer."""
import io
import json
import threading
from pathlib import Path

MODEL_ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'ocr'
LOCK = threading.Lock()
_engine = None
MAX_PIXELS = 24_000_000


def engine():
    global _engine
    if _engine is None:
        from rapidocr import RapidOCR, ModelType, OCRVersion
        models = json.loads((MODEL_ROOT / 'models.json').read_text(encoding='utf-8'))
        paths = {key: MODEL_ROOT / value['file'] for key, value in models.items()}
        if not all(path.is_file() for path in paths.values()):
            raise ValueError('Нет моделей распознавания. Используйте полный EXE или выполните prepare_ocr.py при сборке.')
        _engine = RapidOCR(params={
            'Global.log_level': 'error', 'Global.text_score': .35,
            'Global.max_side_len': 2600,
            'EngineConfig.onnxruntime.intra_op_num_threads': 2,
            'EngineConfig.onnxruntime.inter_op_num_threads': 1,
            'Det.model_path': str(paths['det']), 'Det.ocr_version': OCRVersion.PPOCRV5,
            'Det.model_type': ModelType.MOBILE, 'Det.limit_side_len': 1600, 'Det.limit_type': 'max',
            'Cls.model_path': str(paths['cls']),
            'Rec.model_path': str(paths['rec']), 'Rec.lang_type': 'cyrillic',
            'Rec.ocr_version': OCRVersion.PPOCRV5, 'Rec.model_type': ModelType.MOBILE,
        })
    return _engine


def recognize(image):
    """Return spatially ordered rows, retaining low-confidence warnings."""
    from PIL import ImageOps
    if image.width * image.height > MAX_PIXELS:
        raise ValueError('Изображение слишком большое: максимум 24 мегапикселя. Обрежьте область с условиями.')
    image = ImageOps.exif_transpose(image).convert('RGB')
    # Small screenshots benefit from enlargement; cap memory before inference.
    if image.width < 1200:
        factor = min(2, 1200 / image.width, (MAX_PIXELS / (image.width * image.height)) ** .5)
        image = image.resize((round(image.width * factor), round(image.height * factor)))
    with LOCK:
        result = engine()(image)
    items = []
    boxes = result.boxes if result.boxes is not None else []
    for box, text, score in zip(boxes, result.txts or [], result.scores or []):
        text = str(text).strip()
        if not text:
            continue
        ys = [float(point[1]) for point in box]
        items.append({'x': min(float(p[0]) for p in box), 'y': (min(ys)+max(ys))/2, 'h': max(ys)-min(ys), 'text': text, 'score': float(score)})
    rows = []
    for item in sorted(items, key=lambda item: (item['y'], item['x'])):
        row = next((row for row in reversed(rows[-3:]) if abs(row[0]['y']-item['y']) < min(row[0]['h'], item['h'])*.5), None)
        if row is None:
            rows.append([item])
        else:
            row.append(item)
    text = '\n'.join('\t'.join(item['text'] for item in sorted(row, key=lambda item: item['x'])) for row in rows)
    if not text.strip():
        raise ValueError('Текст не распознан. Загрузите более чёткий скриншот или вставьте текст вручную.')
    low = sum(item['score'] < .8 for item in items)
    return text, ([f'Нечётких фрагментов: {low}. Сверьте особенно числа и обозначения модели с оригиналом.'] if low else [])


def read_image(raw):
    from PIL import Image, UnidentifiedImageError
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise ValueError('Изображение слишком большое: максимум 24 мегапикселя.')
            image.load()
            return recognize(image)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError('Не удалось прочитать изображение. Используйте PNG, JPG или WEBP.') from exc
