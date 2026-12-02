# Передача QA. Исправление штрихкодов

## Причина и изменение

В исходной версии главный экран открывал один и тот же обработчик без отдельного состояния режима. Выбрать поведение «Штрихкод» было невозможно. Фото в слоте BARCODE не разрешало отправку, потому что `canSubmit` и `launchScan` требовали PRIMARY. Таким образом, для одиночного фото BARCODE ML Kit вообще не вызывался и POST отсутствовал. Сценарии с PRIMARY уже передавали результат сканера в ScanClient строкой. Потеря ведущих нулей в multipart не воспроизведена.

Добавлен режим ScanMode в ScanViewModel и переключатель «Состав»/«Штрихкод» в панели, открываемой с главного экрана. Единственное фото BARCODE теперь становится обязательной частью photo. Два снимка продолжают передаваться как photo и barcode_photo. Чтение идёт сначала с PRIMARY, затем с BARCODE, если код отсутствует. Одиночное фото читается ровно один раз. Код доступен в состоянии scannedBarcode и показывается при загрузке, ошибке и запросе пересъёмки. При сетевом повторе повторно используется тот же запрос.

В режиме «Штрихкод» отсутствие кода даёт сообщение «Не удалось считать штрихкод. Снимите его крупнее и без бликов или выберите другое фото.» и действие «Изменить фото». Пользователь может повторно открыть камеру или галерею. В режиме «Состав» отсутствие кода сохраняет отправку на OCR.

ML Kit 17.3.0 получает bitmap через существующий loadPhotoBitmap, который применяет EXIF-поворот и отражение. InputImage получает rotation=0 после этой коррекции. Смена ориентации в этом пути не потребовалась. Добавлена нормализация случая, когда ML Kit классифицирует EAN-13 с начальным 0 как UPC-A из 12 цифр. Строка приводится к GTIN-13 без преобразования в число. В обработчике завершения проверяется активность coroutine перед возвратом результата.

## Изменённые файлы

- `app/src/main/java/com/example/scanbite/ui/scan/ScanViewModel.kt`
- `app/src/main/java/com/example/scanbite/ui/scan/ScanScreen.kt`
- `app/src/main/java/com/example/scanbite/barcode/BarcodeScanner.kt`
- `app/src/test/java/com/example/scanbite/ui/scan/ScanViewModelTest.kt`
- `app/src/test/java/com/example/scanbite/barcode/BarcodeValueTest.kt`
- `app/src/androidTest/java/com/example/scanbite/ui/scan/BarcodeFlowTest.kt`
- `app/src/androidTest/java/com/example/scanbite/ui/ScanNavigationTest.kt`
- `app/src/androidTest/assets/barcodes/` с контрольными изображениями.
- `docs/scan-api.md` и этот отчёт. Формат HTTP-запроса сохранён.

## Фактические результаты

Контрольный EAN-13 — `0123456789012`, корректная контрольная цифра. Изображения находятся в `app/src/androidTest/assets/barcodes/ean13-0123456789012.png` и `ean13-exif6.jpg`. Второй файл содержит повёрнутые пиксели и EXIF Orientation=6. Фото реальной упаковки `package-no-barcode.png` содержит состав «Доширака», видимого товарного штрихкода на нём нет. Оно служит отрицательным примером. Положительная проверка фото реальной упаковки со штрихкодом остаётся открытой.

Прямая компиляция исходников приложения, JVM-тестов и androidTest прошла сначала компилятором Kotlin 2.4.0 из Android Studio, затем повторно компилятором 2.2.10 и Compose/Serialization-плагинами 2.2.10 из локального кэша. Версия Kotlin проекта в Gradle осталась 2.2.10. Оба JUnitCore-прогона выполнили по 25 тестов, OK. В JVM-тестах сканер подменён. Проверены PRIMARY → код, PRIMARY без кода → BARCODE с кодом, единственный BARCODE → photo, ведущий 0, отказ отправки при отсутствии кода в режиме «Штрихкод», повторная отправка и OCR без кода. Маппинг ответа catalog_status=not_found проверен с подменой API. Случай «ML Kit вернул код, но сетевой слой его потерял» в этих проверках не воспроизведён.

Дополнительно настоящие ScanClient/OkHttp сформировали multipart с контрольными PNG. Точные байты отправлены реальному FastAPI через протокол Uvicorn H11/socketpair, с настоящим PaddleOCR и штатной SQLite. Значение barcode для этого независимого прогона задано явно, ML Kit в нём не участвовал. TCP-порт в этой среде недоступен.

| Сценарий | Снимок для ML Kit в коде и unit-тесте | barcode в реальном multipart | Фактический FastAPI |
| --- | --- | --- | --- |
| Код на основном фото | PRIMARY, сканер подменён | `0123456789012` | [503 technical_error/catalog_unavailable](fixtures/barcode-http/primary.json). Сам снимок содержит только EAN, состава на нём нет. |
| Код только на отдельном фото | PRIMARY без кода, затем BARCODE, сканер подменён | `0123456789012`, есть barcode_photo | [200 ok/unavailable](fixtures/barcode-http/separate.json), состав из OCR основного фото. |
| Единственный BARCODE | BARCODE один раз, сканер подменён | `0123456789012`, есть photo, нет barcode_photo | [503 technical_error/catalog_unavailable](fixtures/barcode-http/barcode_only.json). |
| Читаемое фото состава без кода | PRIMARY, null от подменённого сканера | Часть barcode отсутствует | [200 ok/not_checked](fixtures/barcode-http/ingredients_only.json), uploaded_photo_ocr. |

503 относится к недоступности внешнего каталога при отсутствии состава на снимке. Ответ not_found от живого Open Food Facts не получен. Ошибка каталога и отсутствие считанного кода различаются.

## Незавершённый прогон на устройстве

Настоящий ML Kit на эмуляторе или телефоне в этом сеансе не запускался. Реальные входы CameraX и системного выбора фото через UI не выполнены. Успехом эти проверки не отмечены.

Команда `"$HOME/Library/Android/sdk/platform-tools/adb" devices -l` завершилась с `ADB server didn't ACK` и `could not install *smartsocket* listener: Operation not permitted`.

Команда сборки с доступным для записи GRADLE_USER_HOME завершилась до задач компиляции:

```text
Could not create service of type FileLockContentionHandler
java.net.SocketException: Operation not permitted
```

Поэтому сборка нового APK через Gradle, его установка и connectedDebugAndroidTest остаются открытыми. Прямая компиляция Kotlin и успешный JUnit-прогон подтверждают только соответствующие проверки исходников и JVM-логики.

## Команды и шаги воспроизведения

Из корня проекта на машине с доступными ADB и сокетами:

```bash
export JAVA_HOME='/Applications/Android Studio.app/Contents/jbr/Contents/Home'
./gradlew :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
./gradlew :app:connectedDebugAndroidTest \
  -Pandroid.testInstrumentationRunnerArguments.class=com.example.scanbite.ui.scan.BarcodeFlowTest
"$HOME/Library/Android/sdk/platform-tools/adb" logcat -d -s ScanBiteBarcodeQA
```

BarcodeFlowTest выполняет настоящее чтение ML Kit PNG и JPEG с EXIF. Затем для каждого из трёх расположений фото проверяет подготовку входа Camera-файл и Gallery-URI, итоговые бинарные части и равенство считанного кода полю barcode. В этом тесте ответ API подменён на not_found и явно подписан `(stub)` в логе. Системный интерфейс камеры и выборщика фото этим тестом не управляется. Отдельный ScanNavigationTest проверяет открытие режима из главного экрана.

Для ручного сквозного прогона запустите FastAPI по инструкции backend-server и соберите приложение с нужным адресом:

```bash
./gradlew :app:installDebug -PscanApiBaseUrl=http://10.0.2.2:8011/
```

1. Откройте круговую кнопку сканирования. В режиме «Состав» выберите EAN как основное фото и нажмите «Отправить». Повторите через камеру с контрольным кодом перед объективом.
2. Выберите читаемый состав в основном слоте и EAN во втором. Повторите для камеры и галереи. В запросе ожидаются photo, barcode_photo, barcode=`0123456789012`, allergens.
3. Начните новое сканирование, выберите «Штрихкод» и добавьте только EAN. Отправка должна быть доступна. В запросе ожидаются photo, barcode=`0123456789012`, allergens.
4. В режиме «Штрихкод» выберите фото без кода. Ожидается понятное сообщение с возможностью заменить фото, без POST. В режиме «Состав» тот же читаемый состав должен уйти на OCR без barcode.
5. Повторите положительные сценарии на настоящей упаковке с чётким видимым штрихкодом. Запишите rawValue/формат ML Kit, нормализованный код, multipart.barcode, HTTP-код, catalog_status. Ответ not_found фиксируйте отдельно от null результата ML Kit.

Для завершения заблокированной проверки требуется выполнить connectedDebugAndroidTest вне ограниченной среды с подключённым эмулятором или телефоном. Положительное реальное фото упаковки потребуется для последнего ручного шага.

## Независимая повторная проверка QA, 30 ноября 2026

Прочитаны AGENTS.md, контракт и передача выше. Сценарии на устройстве остаются открытыми. Первой неуспешной командой проверки устройства стала:

```bash
"$HOME/Library/Android/sdk/platform-tools/adb" devices -l
```

Код выхода `1`, точный блокер — `could not install *smartsocket* listener: Operation not permitted`, затем `adb: failed to check server version: cannot connect to daemon`. Состояние устройства `device` не получено.

```bash
./gradlew :app:assembleDebug -PscanApiBaseUrl=http://10.0.2.2:8001/
```

Сборка завершилась с кодом `1` до компиляции: `java.io.FileNotFoundException: /Users/vladislav/.gradle/wrapper/dists/gradle-9.6.0-bin/42k10rwplmzkhuboz9kdazi7s/gradle-9.6.0-bin.zip.lck (Operation not permitted)`. Актуальный debug APK в этом прогоне не собран и не установлен.

### Сценарии на устройстве

| Шаг и вход | Ожидаемый результат | Фактическое чтение ML Kit | Код, полученный FastAPI | Каталог и статус проверки |
| --- | --- | --- | --- | --- |
| «Штрихкод», галерея, только `ean13-0123456789012.png` | Считано `0123456789012`, отправлена часть `photo` и тот же `barcode` без потери нуля. | Не получен — нет доступа через ADB. | Запрос из приложения не получен. | Ответ каталога не получен. **не выполнено** |
| «Штрихкод», камера, настоящая упаковка | Номер совпадает с цифрами на упаковке и полем запроса. | Не получен — камера не проверена, положительное фото упаковки не предоставлено. | Запрос не получен. | **не выполнено** |
| «Штрихкод», галерея, `ingredients.png` без кода | Понятное сообщение, «Изменить фото», возможность замены, 0 запросов. | На устройстве не получен. В JVM подмена вернула `null`. | Отсутствие POST с устройства не проверено. | Каталог не должен вызываться. **не выполнено** на устройстве |
| «Состав», галерея, `ingredients.png` без кода | Фото отправлено без `barcode`, настоящий OCR получает состав. | На устройстве не получен. В JVM подмена вернула `null`. | Новый запрос из приложения не получен. | **не выполнено** на устройстве |

Недоступность OFF или `not_found` допускаются после подтверждённого считывания и приёма точного кода сервером. В этом повторном прогоне этих двух подтверждений с устройства нет.

### Доступные JVM-проверки

Актуальные `BarcodeValueTest` и `ScanViewModelTest` запущены через JUnitCore с временными заглушками ML Kit, DataStore, Retrofit и BuildConfig. Нормализация, ViewModel и OkHttp взяты из текущих исходников. Проверяется результат подменённого сканера. Настоящее распознавание изображения ML Kit в JVM не выполняется.

Временная копия прежнего скрипта полной компиляции сначала завершилась на отсутствии сгенерированного `R` и метода `Response.success` в заглушке. Для проверки логики отдельно скомпилирован нужный набор компонентов:

```bash
qa_dir=/tmp/scanbite-barcode-qa.aYysra
qa_cp=$(cat "$qa_dir/classpath")
kotlinc="/Applications/Android Studio.app/Contents/plugins/Kotlin/kotlinc"
"$kotlinc/bin/kotlinc" -jvm-target 11 -cp "$qa_cp" \
  -Xplugin="$kotlinc/lib/kotlinx-serialization-compiler-plugin.jar" \
  -include-runtime -d "$qa_dir/check.jar" "$qa_dir/"*.kt \
  app/src/main/java/com/example/scanbite/data app/src/main/java/com/example/scanbite/barcode \
  app/src/main/java/com/example/scanbite/ui/scan/ScanViewModel.kt \
  app/src/main/java/com/example/scanbite/ui/scan/ScanPhotoFiles.kt \
  app/src/test/java/com/example/scanbite/barcode app/src/test/java/com/example/scanbite/ui/scan
java -cp "$qa_dir/check.jar:$qa_cp" org.junit.runner.JUnitCore \
  com.example.scanbite.barcode.BarcodeValueTest com.example.scanbite.ui.scan.ScanViewModelTest
```

Ожидалось прохождение набора. Фактически `OK (12 tests)`, `Time: 0,105`, код выхода `0`. **пройдено с подменами**. Подтверждены нормализация UPC-A в `0123456789012`, сохранение ведущих нулей, одиночный BARCODE как обязательный `photo`, отказ от отправки при отсутствии кода в режиме BARCODE, отправка без кода в режиме INGREDIENTS и повтор прежнего запроса. Новых дефектов в этих проверках не обнаружено. Исправление на настоящем ML Kit и устройстве пока не подтверждено.

### Команды для обычного Terminal macOS

В первом окне из корня проекта импортировать контрольный набор в отдельную SQLite и запустить настоящий FastAPI. Обёртка парсера только печатает фактически принятый код, остальные сервисы работают штатно. Это диагностическое журналирование в памяти отдельного процесса.

```bash
cd /Users/vladislav/Documents/programmingKotlin/ScanBite
qa_dir=$(mktemp -d /tmp/scanbite-barcode-terminal.XXXXXX)
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest backend/tests/fixtures/reference_data/manifest.json --db "$qa_dir/reference.sqlite3" &&
SCANBITE_DB_PATH="$qa_dir/reference.sqlite3" .venv/bin/python -B - <<'PY'
import uvicorn
from backend.app.api import scan_routes

original_parse = scan_routes._parse_form
def logged_parse(content_type, body):
    form = original_parse(content_type, body)
    print(f"QA FastAPI received barcode={form.barcode!r}", flush=True)
    return form

scan_routes._parse_form = logged_parse
uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8001, access_log=True)
PY
```

Во втором окне выполнить:

```bash
cd /Users/vladislav/Documents/programmingKotlin/ScanBite
export JAVA_HOME='/Applications/Android Studio.app/Contents/jbr/Contents/Home'
export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"
adb devices -l
./gradlew :app:testDebugUnitTest :app:installDebug -PscanApiBaseUrl=http://10.0.2.2:8001/
adb shell am start -n com.example.scanbite/.MainActivity
./gradlew :app:connectedDebugAndroidTest -PscanApiBaseUrl=http://10.0.2.2:8001/ \
  -Pandroid.testInstrumentationRunnerArguments.class=com.example.scanbite.ui.scan.BarcodeFlowTest
adb logcat -d -s ScanBiteBarcodeQA
adb push app/src/androidTest/assets/barcodes/ean13-0123456789012.png /sdcard/Download/
adb push app/src/androidTest/assets/barcodes/ingredients.png /sdcard/Download/
adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE \
  -d file:///sdcard/Download/ean13-0123456789012.png
adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE \
  -d file:///sdcard/Download/ingredients.png
```

При нескольких устройствах задать `ANDROID_SERIAL` нужного эмулятора. В `BarcodeFlowTest` вызов ML Kit настоящий, ответ API подменён и подписан `(stub)`. Его журнал не подтверждает приём кода FastAPI.

Для сквозного подтверждения вручную выбрать режим «Штрихкод» и EAN из галереи без основного фото. Сопоставить показанный в приложении код со строкой `QA FastAPI received barcode='0123456789012'`, HTTP-ответом и сообщением каталога на экране. Затем выбрать `ingredients.png` в том же режиме: ожидается «Не удалось считать штрихкод. Снимите его крупнее и без бликов или выберите другое фото.», действие замены и отсутствие новой строки POST. Повторить с этим фото в режиме «Состав»: ожидается POST с `barcode=None` и состав из OCR. Камеру повторить на реальной упаковке, сверив цифры до отправки. Статусы этих ручных сценариев остаются «не выполнено» до получения результатов.

## Проверка barcodeImage.png с кодом 4607065580223

Вход найден в `/Users/vladislav/Downloads/barcodeImage.png`. На изображении визуально прочитаны цифры `4607065580223`. SHA-256 файла — `f47567f18996e1b57f3e7a12ac7b76f16cabbdd67b3c8588bbc954ac56b737b4`. Само визуальное чтение цифр не подтверждает результат ML Kit.

### Первая ошибка Android-прогона

```bash
"$HOME/Library/Android/sdk/platform-tools/adb" devices -l
```

Код выхода `1`, `ADB server didn't ACK`, `could not install *smartsocket* listener: Operation not permitted`. Доступ к устройству не получен.

```bash
./gradlew :app:assembleDebug -PscanApiBaseUrl=http://10.0.2.2:8001/
```

Код выхода `1` до компиляции: `java.io.FileNotFoundException: /Users/vladislav/.gradle/wrapper/dists/gradle-9.6.0-bin/42k10rwplmzkhuboz9kdazi7s/gradle-9.6.0-bin.zip.lck (Operation not permitted)`. В каталоге сборки найден ранее созданный APK, его актуальность и установка в этом прогоне не подтверждены.

| Сценарий | Ожидание | Фактический результат | Статус |
| --- | --- | --- | --- |
| Настоящий ML Kit на приложенном PNG | Считано `4607065580223`. | ML Kit не запускался из-за недоступности ADB. | не выполнено |
| Камера на реальной упаковке | Код совпадает с цифрами упаковки и полем запроса. | Камера недоступна для прогона, положительное фото реальной упаковки с кодом не предоставлено. | не выполнено |
| Отправка из ScanBite и код на FastAPI | Приложение передало считанную строку `4607065580223`. | Запроса из Android нет. Независимые серверные запросы описаны ниже. | не выполнено |

### Реальный каталог

```bash
curl --noproxy '*' -sS -i --connect-timeout 3 --max-time 12 \
  'https://world.openfoodfacts.org/api/v2/product/4607065580223.json?fields=code,product_name,product_name_ru,ingredients_text_ru,image_front_url'
```

Ожидался ответ API с найденной карточкой или подтверждением её отсутствия. Фактически код выхода `6`: `curl: (6) Could not resolve host: world.openfoodfacts.org`. HTTP-статус и ответ каталога отсутствуют. Статус проверки каталога — **не выполнено** из-за DNS. Наличие товара не установлено.

### Независимый HTTP-прогон FastAPI

Временный скрипт отправил бинарные multipart-части в настоящий FastAPI через Uvicorn H11/socketpair. SQLite создана отдельно из контрольного манифеста. PaddleOCR работал настоящими моделями. Код в первых двух запросах задан вручную из задания. Парсер FastAPI записал принятое поле `barcode`, а вызов адаптера каталога проверен на точное равенство коду. Источник этих POST — Python-тест.

```bash
qa_dir=/tmp/scanbite-460706-qa.V2xSHM
PADDLE_PDX_CACHE_HOME="$qa_dir" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  PYTHONPATH="$PWD" .venv/bin/python -B "$qa_dir/check.py"
```

| Вход и ожидаемый результат | Результат считывания | Код, полученный FastAPI | Ответ каталога и фактический HTTP-ответ | Статус |
| --- | --- | --- | --- | --- |
| `photo=barcodeImage.png`, `barcode=4607065580223`, `allergens=[]`, подмена сбоя каталога. Ожидается техническая ошибка, если OCR не извлёк состав. | ML Kit не участвовал, код задан явно. | `4607065580223` | Подмена `CatalogUnavailable("QA DNS outage")`. `503 technical_error`, `error.code=catalog_unavailable`, `retryable=true`, сообщение «Каталог временно недоступен. Повторите отправку фото.» | пройдено с подменой каталога |
| Тот же PNG и код, подмена отсутствующего товара. Ожидается пересъёмка состава. | ML Kit не участвовал, код задан явно. | `4607065580223` | Подмена `find_product → None`. `200 unreadable_photo/not_found`, `product=null`, «Товар пока не найден в каталоге», `next_action=retake_ingredients_photo`. | пройдено с подменой каталога |
| Отдельный снимок `backend/tests/fixtures/result-analysis/additives-control.png`, без `barcode`, `allergens=[]`. Ожидается OCR состава и поиск добавок. | ML Kit не участвовал. Настоящий OCR. | `None`, часть кода отсутствует | Каталог пропущен. `200 ok/not_checked`, `source=uploaded_photo_ocr`. Распознано «Состав: мука, стабилизаторы (Е501і, Е412, Е452і), Е536, усилитель вкуса Е621, куркумины (Е100), Е9999.» Найдена известная `E100`, `E9999` сохранён как неизвестный. | пройдено на сервере |

В ограниченной тестовой базе также отсутствуют E501(i), E412, E452(i), E536 и E621, поэтому в этом прогоне они имеют статус неизвестных. Прогон завершился `Ran 1 test in 4.418s`, `OK`, три подслучая. Новых дефектов серверного контракта в этих сценариях не обнаружено.

### Продолжение в обычном Terminal macOS

```bash
cd /Users/vladislav/Documents/programmingKotlin/ScanBite
export JAVA_HOME='/Applications/Android Studio.app/Contents/jbr/Contents/Home'
export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"
adb devices -l
./gradlew :app:installDebug -PscanApiBaseUrl=http://10.0.2.2:8001/
adb push "$HOME/Downloads/barcodeImage.png" /sdcard/Download/
adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE \
  -d file:///sdcard/Download/barcodeImage.png
adb shell am start -n com.example.scanbite/.MainActivity
```

Для сервера использовать команду с временной SQLite и журналированием фактически принятого `barcode` из предыдущего раздела. В приложении выбрать «Штрихкод», открыть PNG из галереи и записать показанный код, строку `QA FastAPI received barcode='4607065580223'` и HTTP-ответ. Отказ каталога или `not_found` следует записать отдельно. Доказательств фактического считывания ML Kit и передачи из ScanBite в текущем прогоне нет.

## Повторная локализация сбоя для 4607065580223

Вход — тот же `/Users/vladislav/Downloads/barcodeImage.png`, SHA-256 `f47567f18996e1b57f3e7a12ac7b76f16cabbdd67b3c8588bbc954ac56b737b4`. Ожидание из задания — `rawValue=4607065580223`, формат `EAN_13`. Подтверждён последний доступный серверный шаг с настоящим запросом к каталогу.

| Сценарий и команда | Ожидание | Фактический результат | Статус |
| --- | --- | --- | --- |
| `"$HOME/Library/Android/sdk/platform-tools/adb" devices -l` | Устройство доступно для запуска ScanBite и ML Kit. | Код `1`, `ADB server didn't ACK`, `could not install *smartsocket* listener: Operation not permitted`. | не выполнено — первый блокер сквозного прогона |
| PNG через ML Kit в ScanBite | `rawValue=4607065580223`, `format=EAN_13`. | Фактические `rawValue` и формат не получены. | не выполнено — недоступен ADB |
| Камера с тем же кодом | Фактический номер совпадает с ожидаемым, формат записан из ML Kit. | Камера не запускалась. Фактические `rawValue` и формат не получены. | не выполнено — недоступен ADB |
| Поле `barcode` из Android на сервере | Совпадает с результатом ML Kit. | Запроса из ScanBite в этом прогоне нет. | не выполнено |
| Прямой multipart через curl к `127.0.0.1:8001` | HTTP-ответ ScanBite. | `curl: (7) Failed to connect to 127.0.0.1 port 8001 after 0 ms: Couldn't connect to server`. | не выполнено по этому TCP-адресу |
| Прямой multipart через HTTP/1.1 Uvicorn H11/socketpair с временной SQLite | FastAPI сохраняет явно переданный код и передаёт его каталогу. При сетевом сбое каталога без читаемого состава — `503 technical_error`. | Парсер принял `4607065580223`, адаптер запросил `4607065580223`. После реального DNS-сбоя получен `503 catalog_unavailable`, `retryable=true`. | пройдено для обработки недоступности каталога |
| Прямой запрос в реальный OFF API v2 | Карточка найдена, подтверждённо отсутствует или зафиксирован сбой. | curl завершился с `6`, `Could not resolve host: world.openfoodfacts.org`. В адаптере `URLError(gaierror(8, 'nodename nor servname provided, or not known'))`. Наличие карточки не установлено. | ошибка внешней зависимости — DNS |

Выполненная команда прямого TCP-запроса:

```bash
curl --noproxy '*' -sS -i --connect-timeout 2 --max-time 8 \
  http://127.0.0.1:8001/api/v1/scan \
  -F "photo=@$HOME/Downloads/barcodeImage.png;type=image/png" \
  --form-string 'barcode=4607065580223' --form-string 'allergens=[]'
```

Диагностика `lsof -nP -iTCP:8001 -sTCP:LISTEN` показала существующий процесс на `10.182.237.51:8001`, а не на loopback. Его SQLite и параметры неизвестны, процесс не изменялся. Серверный прогон выполнен отдельно с временным контрольным импортом.

```bash
qa_dir=/tmp/scanbite-460706-live.jJCk8K
PADDLE_PDX_CACHE_HOME="$qa_dir" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  PYTHONPATH="$PWD" .venv/bin/python -B "$qa_dir/check.py"
```

Скрипт использовал `ScanHTTPCase.post` с бинарной частью PNG и строковыми частями `barcode`, `allergens`. Обёртки парсера и адаптера только записывали вход и исходный результат, затем вызывали настоящие функции. Ответы OFF и OCR не подменялись. PaddleOCR запускался настоящими моделями. Код задан явно, ML Kit в этом запросе не участвовал. Результат — `Ran 1 test in 3.450s`, `OK`, код `0`.

Фактический ответ FastAPI:

```json
{
  "status": "technical_error",
  "error": {
    "code": "catalog_unavailable",
    "message": "Каталог временно недоступен. Повторите отправку фото.",
    "retryable": true
  }
}
```

**Первый сбой сквозного прогона — запуск ADB.** Последний подтверждённый шаг независимого серверного пути — приём точного кода и попытка реального поиска этого кода. Сбой возникает при разрешении DNS-имени OFF до получения HTTP-ответа. Обработка сбоя FastAPI соответствует контракту. Оснований регистрировать потерю кода в backend-android или ошибку обработки карточки в backend-server по этим данным нет. Статус устройства и сравнение с экраном ScanBite остаются «не выполнено».

Для продолжения в обычном Terminal macOS выполнить команды установки из предыдущего раздела. Затем открыть PNG в режиме «Штрихкод» и повторить через камеру. Чтобы получить именно rawValue и формат, поставить в Android Studio breakpoint внутри `BarcodeScanner.read` перед вызовом `retailBarcodeValue(barcode.rawValue, barcode.format)` и записать оба значения, затем нормализованный код. На сервере использовать диагностическое журналирование `QA FastAPI received barcode=...` из этого отчёта. Сравнить его с кодом ML Kit, строкой POST и результатом приложения. Для независимой проверки OFF повторить:

```bash
curl --noproxy '*' -sS -i --connect-timeout 3 --max-time 10 \
  'https://world.openfoodfacts.org/api/v2/product/4607065580223.json?fields=code,product_name,product_name_ru,ingredients_text_ru,image_front_url'
```
