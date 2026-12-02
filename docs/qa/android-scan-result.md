# Передача QA: исправленный ответ сканирования

Проверено 30 ноября 2026. Этот отчёт заменяет описание двух списков свойств в `android-properties.md`.

`ScanResponse.properties` декодирует объект `source/text`. `ScanStage.Result.properties.text` передаёт серверный текст в BreadPanel без пересборки из названий. Для старого ответа без properties или пустого текста используется «Подтверждённых данных для сводки состава нет.». `summary` и сырой состав не подставляются вместо properties. Предупреждения остаются перед хлебом. Раздел «Характеристики ингредиентов» удалён.

DTO добавок уже содержал точные поля `status`, `code`, `name_ru` → `nameRu`, `name`, `function`, `description`, `evidence`, `source`. Экран использует эти данные из ответа, сохранённого в состоянии. Заголовок берёт непустое `nameRu`, затем `name`, сохраняя полный код. Назначение и описание выводятся при наличии. Только `unknown_code` даёт подпись «Неизвестный код» и исходное написание из evidence.

## Фактический JSON

Повторно отправлено [фото «Доширак кимчи»](../../backend/tests/fixtures/result-analysis/doshirak-kimchi.png) с `allergens=[]`, без штрихкода. Реальные FastAPI, Uvicorn H11 через socketpair, PaddleOCR и `backend/data/scanbite.sqlite3`; OCR и анализ не подменялись. TCP-порт не использован из-за ограничений окружения. Получено HTTP 200. Полный новый ответ сохранён в [kimchi.json](../../app/src/test/resources/scan-result/kimchi.json).

Сверка с `docs/scan-api.md` и прежним `after-kimchi-summary.json` подтвердила:

| Код | Название для экрана | Статус |
| --- | --- | --- |
| E536 | ферроцианид калия | known |
| E501(i) | Карбонат калия | known |
| E412 | Гуаровая камедь | known |
| E452(i) | Sodium polyphosphate | known |
| E621 | Глутамат натрия | known |

У E452(i) `name_ru=null`, у E536 `function=null`; это не неизвестные коды. В хлебе: «Подтверждённых данных для сводки состава нет.».

[filled.json](../../app/src/test/resources/scan-result/filled.json) — отдельный синтетический ответ: исходный `after-synthetic-properties.json` дополнен результатом настоящей серверной функции `composition_properties`. Сводка содержит ингредиент «яйца», подтверждённые свойства и насыщенные жиры `3 G на 100 г ингредиента`. Это контроль формата, не пищевой профиль Доширака.

## Проверки

Прямая компиляция всех исходников приложения, JVM-тестов и androidTest: Kotlin 2.2.10 с Compose и Serialization plugins, зависимости из существующего Gradle-кэша. JUnitCore: **OK (31 tests)**. Проверены настоящий JSON через ScanClient, переход ViewModel в Result, пять карточек, предпочтение русского перевода, запасное оригинальное имя, отсутствие назначения, unknown_code, заполненная сводка и сохранение её при предупреждении/summary=null. Android UI-тесты компилируются, но не запускались.

Команды окружения:

```bash
# Прямая компиляция и JUnitCore (скрипт текущей сессии)
python3 /private/tmp/scanbite-compile-properties.py

JAVA_HOME='/Applications/Android Studio.app/Contents/jbr/Contents/Home' \
GRADLE_USER_HOME=/private/tmp/scanbite-gradle.0ZX5fR \
./gradlew --offline --no-daemon :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest

/Users/vladislav/Library/Android/sdk/platform-tools/adb devices -l
```

Gradle остановился до задач: `FileLockContentionHandler`, `java.net.SocketException: Operation not permitted`. ADB: `could not install *smartsocket* listener: Operation not permitted`. Новый APK не собран, запрос из приложения к FastAPI не проверен.

## Предпросмотр и оставшийся прогон

Содержимое состояния экспортировано вызовом реальных Kotlin `ScanStage.Result` и `ScanAdditive.cardContent()` на сохранённых JSON. Созданы и визуально просмотрены статические изображения шириной 412 px:

- [Доширак: хлеб и пять карточек](screenshots/scan-result-kimchi-data-preview.png).
- [Заполненная сводка с добавленным тестовым предупреждением](screenshots/scan-result-filled-data-preview.png).

Изображения отрисованы Pillow и проверяют текст, порядок и переносы в справочном предпросмотре. Они **не являются снимками Compose**, не подтверждают геометрию Android и не заменяют UI-тесты. В изображениях явно указан этот статус.

Открыт существующий экспорт главного фрейма `ScanBite_OpenPencil.fig`: `:private:tmp:scanbite-reference.png` (360×800). Главный экран не менялся. Измеренные отклонения от макета, Android-скриншоты и проверка кнопок на устройстве отсутствуют из-за ADB.

На машине с доступным ADB выполнить:

```bash
./gradlew :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
./gradlew :app:connectedDebugAndroidTest \
  -Pandroid.testInstrumentationRunnerArguments.class=com.example.scanbite.ui.result.ResultScreenTest
```

UI-тесты загружают сохранённые JSON из test assets: проверяют пять карточек и описания, отсутствие подписи неизвестного кода, заполненную сводку, предупреждение перед хлебом, отсутствие старого раздела, показ фото каталога и запасных фото. Затем повторить сканирование исходного фото из приложения с настоящим FastAPI, проверить прокрутку, «Новое сканирование» и сделать Android-скриншоты для обоих ответов.
