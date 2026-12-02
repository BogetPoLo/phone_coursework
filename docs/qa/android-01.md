# ScanBite. QA Android-этапа 1

Критерии сверены с [AGENTS.md](../../AGENTS.md) и [контрактом сканирования](../scan-api.md). Блок «Передача QA» в сообщении отсутствовал. Для командной проверки использованы существующие [тесты клиента](../../app/src/test/java/com/example/scanbite/data/remote/ScanClientTest.kt) и [HTTP-сценарии FastAPI](../../backend/tests/test_scan_api.py).

## Штатные тесты Android

Из корня проекта:

```bash
./gradlew --offline --no-daemon :app:testDebugUnitTest
```

Ожидалось выполнение девяти сценариев `ScanClientTest` и остальных модульных тестов. Фактически Gradle завершился с кодом `1` до запуска тестов:

```text
java.io.FileNotFoundException: /Users/vladislav/.gradle/wrapper/dists/gradle-9.6.0-bin/42k10rwplmzkhuboz9kdazi7s/gradle-9.6.0-bin.zip.lck (Operation not permitted)
```

Повторил запуск напрямую из установленного Gradle с временным каталогом:

```bash
qa_home=$(mktemp -d /tmp/scanbite-gradle.XXXXXX)
dist=$(find "$HOME/.gradle/wrapper/dists/gradle-9.6.0-bin" -type f -path '*/bin/gradle' -print -quit)
GRADLE_USER_HOME="$qa_home" "$dist" --offline --no-daemon :app:testDebugUnitTest
```

Блокировка файла исчезла, но Gradle снова вышел с кодом `1` до выполнения тестов:

```text
Gradle could not start your build.
> Could not create service of type FileLockContentionHandler using BasicGlobalScopeServices.createFileLockContentionHandler().
   > java.net.SocketException: Operation not permitted
```

**Статус — не выполнено.** Среда запрещает нужные Gradle операции с сокетами. Текущий `ScanClientTest` подменяет ответы и `IOException` в интерцепторе OkHttp. Отдельный тестовый HTTP-сервер в нём не используется.

## Серверные HTTP-тесты

```bash
.venv/bin/python -B -m unittest discover -s backend/tests -p test_scan_api.py
```

Ожидались семь успешных сценариев и четыре пропуска без флага OCR. Получено `Ran 11 tests in 0.323s`, `OK (skipped=4)`, код выхода `0`. Статус — **пройдено**. Это тесты FastAPI, в которых multipart формирует Python. Отдельный прогон ниже использует байты multipart, сформированные Kotlin и OkHttp.

## Multipart клиента и ответы FastAPI

В отдельном временном каталоге скомпилировал извлечённые без изменений `ScanPhoto`, `buildScanRequest` и декодер из текущего `ScanApi.kt` вместе с текущим `ScanResponse.kt`. Для этого использовал компилятор Android Studio `2.4.0`, OkHttp `4.12.0`, Okio `3.17.0` и Kotlinx Serialization `1.11.0` из установленных инструментов. Это проверка функций сетевого слоя. Сборка APK и запуск Retrofit на устройстве в неё не входили.

Команды контрольного прогона из корня проекта. Временные `ClientSmoke.kt`, `fastapi_smoke.py` и `classpath` подготовлены в `/tmp/scanbite-android01-qa.Vz3FlR`. `ClientSmokeKt write` сохраняет сериализованный `MultipartBody` и его `Content-Type`. `fastapi_smoke.py` отправляет эти байты в `ScanHTTPCase.request` из серверных тестов и сохраняет фактические HTTP-код и JSON. `ClientSmokeKt read` читает их через Kotlin-декодер и проверяет результаты.

```bash
qa_dir=/tmp/scanbite-android01-qa.Vz3FlR
kotlinc="/Applications/Android Studio.app/Contents/plugins/Kotlin/kotlinc"
qa_cp=$(cat "$qa_dir/classpath")
remote=app/src/main/java/com/example/scanbite/data/remote
"$kotlinc/bin/kotlinc" -classpath "$qa_cp" \
  -Xplugin="$kotlinc/lib/kotlinx-serialization-compiler-plugin.jar" \
  -include-runtime -d "$qa_dir/smoke.jar" "$qa_dir/ClientSmoke.kt" "$remote/ScanResponse.kt"
java -cp "$qa_dir/smoke.jar:$qa_cp" com.example.scanbite.data.remote.ClientSmokeKt write "$qa_dir"
PADDLE_PDX_CACHE_HOME="$qa_dir" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  SCANBITE_CLIENT_CHECK="$qa_dir" PYTHONPATH="$PWD" .venv/bin/python -B "$qa_dir/fastapi_smoke.py"
java -cp "$qa_dir/smoke.jar:$qa_cp" com.example.scanbite.data.remote.ClientSmokeKt read "$qa_dir"
```

FastAPI обработал запросы через Uvicorn H11 и локальную пару сокетов с временной SQLite. Прослушивание TCP-порта не запускалось: проба `socket.bind(("127.0.0.1", 0))` вернула `PermissionError(1, 'Operation not permitted')`. Для проверки частей Python `BytesParser` разобрал фактически записанные `*.bin` и `*.type`. Во всех пяти телах boundary корректен, части не дублируются, бинарные данные совпали с файлами побайтно, текстовые части имели `text/plain; charset=utf-8`. Все изображения в этом прогоне синтетические.

| Вход и зависимости | Ожидание | Фактический multipart и результат декодирования | Статус |
| --- | --- | --- | --- |
| Одно фото, список с кириллицей, код отсутствует. Настоящий OCR. | Только `photo` и `allergens`. `200 ok`, Kotlin `Success`. | `photo=ocr-ru-synthetic.png` (`image/png`), `allergens=["арахис"]`. `200 ok/not_checked`, `Success`, в предупреждении аллерген «арахис». | пройдено |
| Два фото, код с ведущим нулём, список с кириллицей. Карточка OFF подменена. | Обе части фото, точный код, список из двух строк. `200 ok/found` и `catalog_text`. | `photo=ocr-ru-synthetic.png`, `barcode_photo=blank.png` (оба `image/png`), `barcode=0123456789012`, `allergens=["арахис","молоко"]`. `200 ok/found` декодирован как `Success`. `product.barcode` сохранил ведущий ноль, источник — `CATALOG_TEXT`. | пройдено |
| Два фото без считанного кода и с пустым списком. Основной снимок белый, настоящий OCR. | `barcode_photo` присутствует, `barcode` отсутствует, `allergens=[]`. `200 unreadable_photo` и пересъёмка. | `photo=blank.png`, `barcode_photo=ocr-ru-synthetic.png`, `allergens=[]`. `200 unreadable_photo/not_checked` декодирован как `UnreadablePhoto` с `RETAKE_INGREDIENTS_PHOTO`. | пройдено |
| Одно повреждённое PNG, код отсутствует, список пуст. Реальный декодер OpenCV. | `422 invalid_request`, Kotlin `ApiError`, повторяемость `false`. | `photo=broken.png`, `allergens=[]`, других частей нет. `422 invalid_request`, `error.code=invalid_photo`, `retryable=false`. Kotlin вернул `ApiError(422, …)`. | пройдено |
| Одно читаемое фото, код отсутствует, список пуст. Сбой OCR подменён. | `503 technical_error`, Kotlin `ApiError`, повторяемость `true`. | `photo=ocr-ru-synthetic.png`, `allergens=[]`, других частей нет. `503 technical_error`, `error.code=ocr_unavailable`, `retryable=true`. Kotlin вернул `ApiError(503, …)`. | пройдено |

FastAPI вернул JSON для всех пяти запросов. Дополнительно для неполного искусственного тела `200 {"status":"ok"}` Kotlin вернул ожидаемый `UnexpectedResponse(200)`. Это проверка декодера без сервера.

## Сетевой сбой с подменой интерфейса API

В отдельном JVM-прогоне скомпилировал оригинальные `ScanApi.kt` и `ScanResponse.kt` с временными заглушками типов Retrofit и `BuildConfig`. Через конструктор передал `ScanClient` реализацию `ScanApi`, которая один раз выбрасывает `IOException("connection lost")`. Использование заглушек ограничено этим тестом. Подключение через Retrofit и TCP не выполнялось.

```bash
qa_dir=/tmp/scanbite-android01-qa.Vz3FlR
kotlinc="/Applications/Android Studio.app/Contents/plugins/Kotlin/kotlinc"
gradle_lib=$(find "$HOME/.gradle/wrapper/dists/gradle-9.6.0-bin" -type d -path '*/gradle-9.6.0/lib' -print -quit)
qa_cp="$(cat "$qa_dir/classpath"):$gradle_lib/kotlinx-coroutines-core-jvm-1.10.2.jar"
remote=app/src/main/java/com/example/scanbite/data/remote
"$kotlinc/bin/kotlinc" -classpath "$qa_cp" \
  -Xplugin="$kotlinc/lib/kotlinx-serialization-compiler-plugin.jar" \
  -include-runtime -d "$qa_dir/network.jar" \
  "$qa_dir/"{RetrofitStub,RetrofitAnnotations,BuildConfig,NetworkCheck}.kt "$remote/"{ScanApi,ScanResponse}.kt
java -cp "$qa_dir/network.jar:$qa_cp" com.example.scanbite.data.remote.NetworkCheckKt
```

Ожидалось, что один вызов API даст `NetworkError` с исходным исключением, сохраняя его идентичность. Фактический вывод — `NetworkError: java.io.IOException: connection lost; calls=1; same cause=true`. Код выхода `0`. Статус — **пройдено с подменой интерфейса**.

## Дефекты и открытые проверки

В выполненных сценариях отклонений от контракта не обнаружено. Ошибки запуска Gradle относятся к среде.

| Проверка | Статус и причина |
| --- | --- |
| Штатные `ScanClientTest`, включая сценарий с JPEG и сетевой сбой через интерцептор OkHttp | не выполнено — Gradle завершился до тестов. |
| Полный запрос через Retrofit/OkHttp к отдельному тестовому HTTP-серверу или FastAPI по TCP | не выполнено — среда запрещает слушающий сокет. Выполнена проверка сетевого формата по фактическим multipart-байтам через FastAPI H11. |
