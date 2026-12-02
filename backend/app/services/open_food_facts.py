import json
import re
from dataclasses import dataclass
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from ..analysis.product_nutrition import ProductNutrition, from_off


API_URL = "https://world.openfoodfacts.org/api/v2/product"
USER_AGENT = "ScanBite/0.1 (Android food label analysis)"
FIELDS = (
    "lang,lc,product_name_ru,product_name,ingredients_text_ru,ingredients_text,"
    "image_front_url,image_url,image_ingredients_url,selected_images,nutriments,"
    "nutrition_data_per,product_quantity_unit,serving_size"
)
TIMEOUT_SECONDS = 8
IMAGE_HOSTS = {"images.openfoodfacts.org", "static.openfoodfacts.org"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024


class CatalogUnavailable(Exception):
    """Open Food Facts could not provide catalog data or an advertised image."""


@dataclass(frozen=True, slots=True)
class CatalogProduct:
    barcode: str
    name: str | None = None
    image_url: str | None = None
    ingredients_text_ru: str | None = None
    ingredients_image_url: str | None = None
    nutrition: ProductNutrition | None = None


def _text(value: object) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    return None


def _image_url(value: object) -> str | None:
    url = _text(value)
    if url:
        try:
            parts = urlsplit(url)
            if (
                parts.scheme in {"http", "https"}
                and parts.hostname in IMAGE_HOSTS
                and parts.username is None
                and parts.password is None
                and parts.port in {None, 80 if parts.scheme == "http" else 443}
            ):
                return parts._replace(scheme="https", netloc=parts.hostname).geturl()
        except ValueError:
            return None
    return None


class _OpenFoodFactsRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _image_url(newurl) or not newurl.startswith("https://"):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url: str):
    request = Request(url, headers={"User-Agent": USER_AGENT})
    return build_opener(_OpenFoodFactsRedirects()).open(request, timeout=TIMEOUT_SECONDS)


def _selected_images(product: dict, category: str) -> dict:
    selected = product.get("selected_images")
    category_images = selected.get(category) if isinstance(selected, dict) else None
    display = category_images.get("display") if isinstance(category_images, dict) else None
    return display if isinstance(display, dict) else {}


def find_product(barcode: str) -> CatalogProduct | None:
    url = f"{API_URL}/{quote(barcode, safe='')}.json?fields={FIELDS}"
    try:
        with _open(url) as response:
            payload = json.load(response)
    except HTTPError as error:
        error.close()
        if error.code == 404:
            return None
        raise CatalogUnavailable(f"Open Food Facts returned HTTP {error.code}") from error
    except (OSError, ValueError, HTTPException) as error:
        raise CatalogUnavailable("Could not read the Open Food Facts response") from error

    if isinstance(payload, dict) and payload.get("status") == 0:
        return None
    product = payload.get("product") if isinstance(payload, dict) else None
    if not isinstance(product, dict) or payload.get("status") != 1:
        raise CatalogUnavailable("Unexpected Open Food Facts response")

    language = _text(product.get("lang")) or _text(product.get("lc"))
    texts = [_text(product.get("ingredients_text_ru"))]
    if language == "ru":
        texts.append(_text(product.get("ingredients_text")))
    ingredients = next((text for text in texts if text and re.search(r"[а-яё]", text, re.IGNORECASE)), None)

    photos = _selected_images(product, "ingredients")
    ingredients_photo = _image_url(photos.get("ru")) or _image_url(product.get("image_ingredients_url"))
    if not ingredients_photo:
        ingredients_photo = next((url for value in photos.values() if (url := _image_url(value))), None)
    front = _selected_images(product, "front")
    return CatalogProduct(
        barcode=barcode,
        name=_text(product.get("product_name_ru")) or _text(product.get("product_name")),
        image_url=(
            _image_url(front.get("ru"))
            or _image_url(product.get("image_front_url"))
            or _image_url(product.get("image_url"))
            or next((url for value in front.values() if (url := _image_url(value))), None)
        ),
        ingredients_text_ru=ingredients,
        ingredients_image_url=ingredients_photo,
        nutrition=from_off(product),
    )


def download_ingredients_photo(url: str) -> bytes:
    safe_url = _image_url(url)
    if not safe_url:
        raise CatalogUnavailable("Unexpected Open Food Facts image URL")
    try:
        with _open(safe_url) as response:
            photo = response.read(MAX_IMAGE_BYTES + 1)
    except (OSError, HTTPException) as error:
        if isinstance(error, HTTPError):
            error.close()
        raise CatalogUnavailable("Could not download the Open Food Facts image") from error
    if not photo or len(photo) > MAX_IMAGE_BYTES:
        raise CatalogUnavailable("Invalid size of the Open Food Facts image")
    return photo
