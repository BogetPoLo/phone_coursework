import re
from collections.abc import Iterable
from functools import lru_cache
from threading import Lock


DETECTION_MODEL = "PP-OCRv5_mobile_det"
RECOGNITION_MODEL = "eslav_PP-OCRv5_mobile_rec"
_predict_lock = Lock()

_HEADING = re.compile(
    r"\b(?:состав(?:\s+(?:продукта|изделия))?|ингредиенты|ingredients)"
    r"(?:[ \t]+(?=Лапша[:：])|[ \t]*[:：–—-][ \t]*|[ \t]*(?=\n|$))",
    re.IGNORECASE,
)
_SECTION_END = re.compile(
    r"(?:^|(?<=[.!?\n]))[ \t]*(?:пищевая ценность|энергетическая ценность|"
    r"условия хранения|хранить|срок годности|масса нетто|дата изготовления|"
    r"изготовитель|произведено|эффективность\s+кимчи|nutrition facts|"
    r"(?:описание|description)(?=[ \t]*(?:[:：–—-]|\n|$)))\b",
    re.IGNORECASE,
)
_TRACES = re.compile(
    r"\b(?:возможны\s+следы|может\s+содержать|может\s+содержаться|"
    r"могут\s+(?:содержаться|присутствовать)\s+следы|may\s+contain)\b[^.!?\n]*[.!?]?",
    re.IGNORECASE,
)
_WORD = re.compile(r"\b[a-zа-яё]{3,}\b", re.IGNORECASE)


class InvalidPhoto(Exception):
    """The supplied bytes could not be decoded as an image."""


class OCRUnavailable(Exception):
    """The OCR engine could not complete recognition."""


def extract_composition(lines: Iterable[str]) -> str | None:
    text = "\n".join(line.strip() for line in lines if line.strip())
    heading = _HEADING.search(text)
    start = heading.start() if heading else 0
    body_start = heading.end() if heading else start
    end = _SECTION_END.search(text, body_start)
    composition = text[start:end.start() if end else len(text)].strip()
    # OCR line breaks wrap ingredient phrases and nested lists.
    composition = re.sub(r"(?<![.!?:])\n", " ", composition)
    body = text[body_start:end.start() if end else len(text)]
    trace = _TRACES.search(body)
    ingredients = body[:trace.start()] if trace else body
    if not _WORD.search(ingredients):
        return None
    if not heading and sum(bool(_WORD.search(part)) for part in re.split(r"[,;]", ingredients)) < 2:
        return None

    # Retain trace statements even when the label prints them in a separate section.
    for trace in _TRACES.finditer(text):
        original = trace.group().strip()
        if original not in composition:
            composition += f"\n{original}"
    return composition


@lru_cache(maxsize=1)
def _predictor():
    from paddleocr import PaddleOCR

    return PaddleOCR(
        device="cpu",
        text_detection_model_name=DETECTION_MODEL,
        text_recognition_model_name=RECOGNITION_MODEL,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        text_rec_score_thresh=0.5,
    )


def decode_photo(photo: bytes):
    if not photo:
        raise InvalidPhoto("Empty image")
    try:
        import cv2
        import numpy as np
    except (ImportError, OSError) as error:
        raise OCRUnavailable("Could not load the image decoder") from error

    try:
        image = cv2.imdecode(np.frombuffer(photo, dtype=np.uint8), cv2.IMREAD_COLOR)
    except cv2.error as error:
        raise InvalidPhoto("Could not decode the image") from error
    if image is None:
        raise InvalidPhoto("Could not decode the image")
    return image


def recognize_composition(photo: bytes) -> str | None:
    """Return ingredients with any trace statements, or None for a readable image without a usable list."""
    image = decode_photo(photo)
    try:
        # The cached PaddleOCR pipeline is shared and its predictions must not overlap.
        with _predict_lock:
            lines = [line for result in _predictor().predict(image) for line in result["rec_texts"]]
        return extract_composition(lines)
    except Exception as error:
        raise OCRUnavailable("PaddleOCR failed to recognize the image") from error


def recognize_nutrition(photo: bytes):
    """Optional, separate table pass. A failure must not discard a readable composition."""
    from ..analysis.product_nutrition import from_ocr
    import cv2

    image = decode_photo(photo)

    def cells_for(image):
        cells = []
        for result in _predictor().predict(image):
            for text, box in zip(result['rec_texts'], result['rec_polys']):
                cells.append((text, float(box[:, 0].min()), float(box[:, 1].min()),
                              float(box[:, 0].max()), float(box[:, 1].max())))
        return cells

    try:
        with _predict_lock:
            cells = cells_for(image)
            original = from_ocr(cells)
            if original and len(original.values) == 4:
                return original
            heading = next((c for c in cells if re.search(r'пи[щш]евая\s+ценность', c[0], re.I)), None)
            if heading:
                # Upscale only the table, stopping before ingredients. No hardcoded photo coordinates.
                ends = [c[2] for c in cells if c[2] > heading[4] and re.match(r'состав|ингредиенты', c[0], re.I)]
                margin = (heading[4]-heading[2])/2
                bottom = int(min(ends)-margin) if ends else min(image.shape[0], int(heading[4] + 16*(heading[4]-heading[2])))
                table = image[max(0, int(heading[2]-2*margin)):bottom]
                if table.size and table.shape[1] < 1200:
                    enlarged = from_ocr(cells_for(cv2.resize(table, None, fx=3, fy=3)))
                    if not original:
                        return enlarged
                    if enlarged and enlarged.basis == original.basis:
                        from ..analysis.product_nutrition import ProductNutrition
                        first = {v[0]: v for v in original.values}
                        second = {v[0]: v for v in enlarged.values}
                        # Contradictory readings are omitted, rather than choosing a preferred value.
                        values = tuple(first.get(k, second.get(k)) for k in ('energy', 'protein', 'fat', 'carbohydrate')
                                       if (k in first or k in second) and not (k in first and k in second and first[k] != second[k]))
                        return ProductNutrition(original.basis, values, original.source) if values else None
            return original
    except Exception as error:
        raise OCRUnavailable('PaddleOCR failed to recognize nutrition table') from error
