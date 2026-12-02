# ScanBite. Результаты QA этапа 5

Проверка по [AGENTS.md](../../AGENTS.md), [контракту сканирования](../scan-api.md) и [реализации клиента и пояснения](../../backend/app/services/qwen.py). Использовал временную SQLite с контрольным манифестом. Проверил серверный компонент `analyze_composition`. HTTP-маршрут ScanBite в прогоне не участвовал.

## Прогон с подменами

Команда из корня проекта:

```bash
.venv/bin/python -B -m unittest discover -s backend/tests -p test_qwen.py
```

Ожидалось успешное завершение тестов. Фактический результат — `Ran 6 tests in 0.024s`, `OK`, код выхода `0`. Статус — **пройдено**. Тесты подменяют либо `OllamaClient.chat`, либо HTTP-соединение, оставляя настоящий клиент для проверки формата `POST /api/chat`. [Тесты Qwen](../../backend/tests/test_qwen.py)

Дополнительный прогон вызвал `analyze_composition` с `source="uploaded_photo_ocr"` и отдельным `Mock(spec=OllamaClient)` для каждого входа. Число обращений проверено через `client.chat.call_count`, `assert_called_once()` и `assert_not_called()`.

| Сценарий и входные данные | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| Допустимый ответ. «Состав: овёс, сахар.», аллергенов нет. Подмена выбирает допустимую фразу о профиле овса. | `summary.source=qwen`, выбранная фраза передана в `summary.text`, один вызов клиента. | `source=qwen`, один вызов. В `text` передана фраза `По данным USDA, в ингредиенте «овёс» есть клетчатку и магний.` Выбор источника работает, грамматика вынесена в QA-05-01. | пройдено |
| Тайм-аут. «Состав: овёс, сахар.», аллергенов нет. `chat` выбрасывает `TimeoutError("test timeout")`. | `summary.source=template`, краткое пояснение из состава и подтверждённого профиля, одна попытка. | `source=template`, один вызов. Получен текст шаблона, приведённый ниже. | пройдено |
| Ollama недоступен. Тот же состав. `chat` выбрасывает `ConnectionRefusedError("test connection refused")`. | `summary.source=template`, одна попытка. | `source=template`, один вызов, тот же текст шаблона. | пройдено |
| Непригодный ответ. Тот же состав. `chat` возвращает `{"sentences":["Продукт полностью безопасен."]}`. | Неподтверждённая фраза отброшена. Сервер возвращает шаблон после одной попытки. | `source=template`, один вызов, тот же текст шаблона. В автоматических тестах шаблон также получен при невалидном JSON, усечённом ответе и отсутствии обязательной фразы USDA. | пройдено |
| Прямое упоминание. «Состав: овёс, арахис.», личный аллерген «арахис». | `contains`, `summary=null`, 0 вызовов `chat`. | `contains`, `summary=null`. `call_count=0`, `assert_not_called()` прошёл. | пройдено |
| Возможные следы. «Состав: овёс. Предупреждение: может содержать следы арахиса.», личный аллерген «арахис». | `may_contain`, `summary=null`, 0 вызовов `chat`. | `may_contain`, `summary=null`. `call_count=0`, `assert_not_called()` прошёл. | пройдено |
| Сомнительное совпадение. «Состав: овёс, арахисовый крем.», личный аллерген «арахис». | `possible_match`, `summary=null`, 0 вызовов `chat`. | `possible_match`, `summary=null`. `call_count=0`, `assert_not_called()` прошёл. | пройдено |

Фактический текст при возврате шаблона:

> В составе указаны следующие ингредиенты: «овёс» и «сахар». Ингредиент «овёс» содержит клетчатку и магний по данным USDA.

## QA-05-01. Грамматическая ошибка в допустимой фразе USDA

**Статус — ошибка.** Сервер предлагает модели фразу, в которой после «есть» употреблён винительный падеж. Модель может выбрать её без изменений, и сервер примет её как `source=qwen`.

Воспроизведение из корня проекта с подменой `chat`, которая выбирает последний вариант из `allowed_sentences`:

```bash
.venv/bin/python -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from backend.app.analysis import analyze_composition
from backend.app.db.repository import ReferenceRepository
from backend.app.services.qwen import OllamaClient
from backend.scripts.import_reference_data import import_reference_data

with TemporaryDirectory() as directory:
    database = Path(directory) / "reference.sqlite3"
    import_reference_data(Path("backend/tests/fixtures/reference_data/manifest.json"), database)
    client = Mock(spec=OllamaClient)
    client.chat.side_effect = lambda cards, allowed: {"sentences": [allowed[-1]]}
    result = analyze_composition(
        "Состав: овёс, сахар.", [], ReferenceRepository(database),
        source="uploaded_photo_ocr", qwen_client=client,
    )
    print(result["summary"])
    client.chat.assert_called_once()
PY
```

**Ожидание.** Принимаемый русский текст грамматически корректен, например «По данным USDA, в ингредиенте „овёс“ есть клетчатка и магний».

**Фактический результат.**

```text
{'source': 'qwen', 'text': 'По данным USDA, в ингредиенте «овёс» есть клетчатку и магний.'}
```

## Повторная проверка QA-05-01

### Прогон с подменой

Повторил команду из раздела воспроизведения QA-05-01 на текущем коде с временной SQLite. Вход — «Состав: овёс, сахар.», список аллергенов `[]`. Подмена `OllamaClient.chat` выбрала последнее предложение о нутриентах из `allowed_sentences`.

Ожидались один вызов клиента, `summary.source=qwen` и грамматически корректная фраза «По данным USDA, ингредиент „овёс“ содержит клетчатку и магний». Фактический результат:

```text
chat.call_count: 1
summary: {'source': 'qwen', 'text': 'По данным USDA, ингредиент «овёс» содержит клетчатку и магний.'}
```

Код выхода `0`. Некорректная фраза из исходного воспроизведения отсутствует в `allowed_sentences`. Статус — **пройдено**.

### Полный прогон серверных тестов

```bash
.venv/bin/python -B -m unittest discover -s backend/tests
```

Ожидалось успешное завершение набора. Фактический результат — `Ran 36 tests in 0.056s`, `OK`, код выхода `0`. Статус — **пройдено**.

### Реальный вызов Ollama при повторной проверке

```bash
curl --noproxy '*' -sS -i --connect-timeout 2 --max-time 4 http://127.0.0.1:11434/api/tags
```

Ожидались HTTP `200` и список моделей для проверки наличия `qwen3:4b-instruct-2507-q4_K_M`. Фактический результат — код выхода `7`:

```text
curl: (7) Failed to connect to 127.0.0.1 port 11434 after 0 ms: Couldn't connect to server
```

Статус проверки ответа модели — **не выполнено**. Локальный Ollama не ответил. Наличие модели не подтверждено, запрос к `/api/chat` не отправлялся.

**Итоговый статус дефекта — исправлен.** Повторный прогон с подменой подтвердил исправление фразы, которую сервер предлагает модели и использует в пояснении после выбора.

## Реальный вызов Ollama при первичной проверке

Команда проверки доступности локального API:

```bash
curl --noproxy '*' -sS -i --connect-timeout 2 --max-time 4 http://127.0.0.1:11434/api/tags
```

Ожидался HTTP `200` со списком моделей, включая `qwen3:4b-instruct-2507-q4_K_M`. Фактический результат — код выхода `7`:

```text
curl: (7) Failed to connect to 127.0.0.1 port 11434 after 0 ms: Couldn't connect to server
```

`command -v ollama` не вывела путь. Ollama не найден в проверенных стандартных каталогах приложений и CLI, каталог `~/.ollama/models` отсутствует. Запрос выполнялся через тот же локальный адрес, который использует клиент ScanBite.

**Статус проверки ответа модели — не выполнено.** Для прогона нужен доступный Ollama на `127.0.0.1:11434` с установленной моделью `qwen3:4b-instruct-2507-q4_K_M`. Запрос `/api/tags` не подтвердил наличие модели, `POST /api/chat` к реальному сервису не отправлялся. После появления сервиса вход для проверки — «Состав: овёс, сахар.» с пустым списком аллергенов и тем же контрольным справочником. Ожидается краткий русский текст о подтверждённых характеристиках с `summary.source=qwen`.
