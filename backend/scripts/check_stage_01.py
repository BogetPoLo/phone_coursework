"""Install the pinned dependencies and run the stage 1 QA checks."""

import argparse
import importlib.metadata
import re
import shlex
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener


ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
FIXTURE = ROOT / "docs/qa/fixtures/ocr-ru-synthetic.png"


def install(requirements: dict[str, str], *packages: str) -> None:
    command = ["uv", "pip", "install", "--python", sys.executable]
    command.extend(requirements[package] for package in packages)
    print(shlex.join(command), flush=True)
    subprocess.run(command, cwd=ROOT, check=True)


def check_http() -> None:
    command = [
        sys.executable, "-B", "-m", "uvicorn", "app.main:app",
        "--host", "127.0.0.1", "--port", "0",
    ]
    print(f"cd {shlex.quote(str(BACKEND))} && {shlex.join(command)}", flush=True)
    with tempfile.TemporaryDirectory(prefix="scanbite-health-") as directory:
        log_path = Path(directory) / "uvicorn.log"
        with log_path.open("w") as log:
            server = subprocess.Popen(command, cwd=BACKEND, stdout=log, stderr=log)
            try:
                deadline = time.monotonic() + 15
                while True:
                    output = log_path.read_text(errors="replace")
                    address = re.search(
                        r"Uvicorn running on (http://127\.0\.0\.1:\d+)", output
                    )
                    if address:
                        break
                    if server.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError(f"Uvicorn failed to start:\n{output}")
                    time.sleep(0.1)

                url = address[1] + "/health"
                opener = build_opener(ProxyHandler({}))
                passed = True
                for attempt in (1, 2):
                    try:
                        response = opener.open(url, timeout=5)
                    except HTTPError as error:
                        response = error
                    except URLError as error:
                        print(f"GET {url} ({attempt}): {error}")
                        passed = False
                        continue
                    with response:
                        body = response.read()
                        content_type = response.headers.get_content_type()
                        print(
                            f"GET {url} ({attempt}): {response.status} {content_type} "
                            f"{body.decode(errors='replace')}"
                        )
                        actual = (response.status, content_type, body)
                        if actual != (200, "application/json", b'{"status":"ok"}'):
                            passed = False
                if not passed:
                    raise RuntimeError("Both GET /health requests must return the expected response")
            finally:
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        server.kill()
                        server.wait()


def check_ocr(image: Path) -> None:
    import paddle
    from paddleocr import PaddleOCR

    for package in ("paddlepaddle", "paddleocr"):
        print(f"{package}=={importlib.metadata.version(package)}", flush=True)
    paddle.utils.run_check()

    print(f"OCR input: {image}", flush=True)
    ocr = PaddleOCR(
        device="cpu",
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="eslav_PP-OCRv5_mobile_rec",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )
    lines = [line for result in ocr.predict(str(image)) for line in result["rec_texts"]]
    print("\n".join(lines))
    recognized = " ".join(" ".join(lines).casefold().split())
    if not recognized:
        raise RuntimeError("OCR returned no text")
    if image == FIXTURE:
        for phrase in ("овсяные хлопья", "сахар", "следы арахиса"):
            if phrase not in recognized:
                raise RuntimeError(f"OCR did not recognize the expected fragment: {phrase}")
        print("Synthetic image passed. A real Russian label is still required.")
    else:
        print("OCR returned text. Compare it with the label transcription.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", type=Path, default=FIXTURE)
    image = parser.parse_args().image.resolve()
    if sys.version_info[:2] != (3, 13):
        parser.error("Run with the Python 3.13 interpreter in the repository .venv")

    requirements = {
        line.split("==", 1)[0]: line
        for line in (BACKEND / "requirements.txt").read_text().splitlines()
        if "==" in line and not line.startswith("#")
    }
    status = 0
    for stage, packages, check in (
        ("HTTP", ("fastapi", "uvicorn"), check_http),
        ("OCR", ("paddlepaddle", "paddleocr"), lambda: check_ocr(image)),
    ):
        try:
            install(requirements, *packages)
            check()
        except Exception:
            print(f"{stage}: incomplete", file=sys.stderr, flush=True)
            traceback.print_exc()
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
