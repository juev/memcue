# Обмен данными между моделью и memcue: контракт, идентификаторы, tombstone и синхронизация, декабрь 2026

**Статус: исследование, решение не принималось.** Документ собирает шесть read-only исследований одной темы — что
именно передаётся между моделью и memcue, что из этого необходимо, а что является кандидатом на сокращение. Это отчёт
о состоянии и измерениях, а не список рекомендаций: ни один вариант не выбран и не отвергнут окончательно.

## Вопрос и границы

Вопрос: какие данные ходят между моделью и memcue на путях поиска, записи и синхронизации; какие метаданные нужны
самому memcue; что можно сократить в model-facing представлении и какова цена каждого сокращения.

Revision: `933fe1619ced623f61547b8ac4737feeddfcc238` (main). Проверка — чтение кода, проектной документации и один
детерминированный синтетический эксперимент без модели. Живая база фактов и транскрипты не использовались. Model calls
не выполнялись; все живые числа — цитаты из существующих отчётов ([hermes-ranked-search-repeat-851.md](hermes-ranked-search-repeat-851.md),
[tool-rendering-756-2026-11.md](tool-rendering-756-2026-11.md),
[tool-rendering-756-quality-2026-11.md](tool-rendering-756-quality-2026-11.md),
[daemon-703-2026-11.md](daemon-703-2026-11.md)).

Последующий [screening метаданных и stale-записей](model-metadata-staleness-2026-12.md) проверил часть открытых
вопросов на 93 синтетических сессиях OpenCode/DeepSeek. Настоящий отчёт описывает исходное исследование и не включает
эти новые результаты в свои измерения.

Обозначения: **(код)** — наблюдение по коду revision с ссылкой `path:line`; **(замер)** — результат синтетического
эксперимента этого документа; **(расчёт)** — вычисление из формулы или из замеренных чисел; **(внешний источник)** —
GitHub issue/PR или внешняя спецификация; **(гипотеза)** — не проверено.

## 1. Текущий контракт «модель ↔ memcue»

### 1.1. Что производит CLI

`search -json` печатает однострочный JSON `{"facts": [...], "hints": [...], "widened"?}`; поля факта — `id`,
`version`, `content`, `origin,omitempty`, `scope,omitempty`, `created` (RFC3339 UTC), `expires,omitempty`
(код: cmd/memcue/facts.go:843-860, сборка — facts.go:862-869). Encoder без отступов, с HTML-escaping по умолчанию
(код: cmd/memcue/invocation.go:259-269). Полей `kind` и `source` в выдаче нет; это задокументировано для модели
(код: plugins/kimi-code/SYSTEM.md:15).

Дефолты и служебные тексты (код):

- `-n 5` (facts.go:637), `-min-score` = `recall.MinScore` = 0.6 (facts.go:638; internal/recall/search.go:20); для
  запроса, похожего на сообщение, floor понижается до `MessageFloor` = 0.45 (search.go:26, 262-266, 296).
- Пустой дефолтный поиск в репозитории повторяется по всем репозиториям с `widened=true` (facts.go:692-700) и hint
  `widenedHint` (facts.go:755); пустой поиск вне shelves может получить `shelfHint` (facts.go:769-786); CJK-запрос —
  `cjkHint` (facts.go:790).
- Plain-вывод без `-json`: строки `ID ORIGIN | CONTENT` через `strings.Fields` (facts.go:740-744), пустой ответ —
  «No stored facts match.» (facts.go:728-731).
- Мутации печатают: `add` → ID (facts.go:245); `correct` → `ID vN` (facts.go:443); `retire` → `ID vN retired`
  (facts.go:476); `reopen` → `ID vN status` (facts.go:496).

Plain-формат **lossy**: `strings.Fields` схлопывает переводы строк и повторные пробелы в content (код:
facts.go:741). Это не тот компактный формат, который был в #756, — см. §6.3.

### 1.2. Путь ответа до модели по адаптерам

CLI один, дальше путь расходится (код):

| Хост | Что видит модель | Служебные добавки |
|---|---|---|
| Claude Code | сырой stdout CLI через Bash; SessionStart → `session-start -part 1 -instructions-only` (plugins/claude-code/hooks/hooks.json:9) | sessionNote (cmd/memcue/session.go:24-37); pitfalls-снапшоты с дедупликацией `deliveredSnapshots` (plugins/claude-code/hooks/register.js:10-15) |
| Codex, Qwen | stdout launcher'а verbatim | persisted pitfalls-снапшоты с sha256-дедупликацией (plugins/codex/scripts/memcue.py:309) |
| Kimi | stdout launcher'а verbatim | SYSTEM.md в system prompt; `pitfalls` → `session-card -pitfalls-only`; состояние не персистится (plugins/kimi-code/README.md) |
| OpenCode | `JSON.stringify(answer, null, 2)` — pretty JSON всего ответа (plugins/opencode/src/tools.ts:119); второй content-part `memcue diagnostic:` при stderr (tools.ts:120); `metadata:{outcome}` — UI-only (tools.ts:121) | `MEMORY_INSTRUCTIONS` пушатся в system при каждом context-build (plugins/opencode/src/index.ts:355) |
| Pi | идентично OpenCode: pretty JSON (plugins/pi/src/tools.ts:71), diagnostic-part (tools.ts:72), `details:{outcome, diagnostic?}` (tools.ts:73-74) | byte-stable секция pitfalls `cachedSnapshot` (plugins/pi/src/extension.ts:34, 148) |
| Hermes | компактный `json.dumps({"facts": [...], "hint": "..."})` с переписанным `hint` (plugins/hermes/memcue/__init__.py:1232-1234); при ≤1 факте или shelf-поиске — второй wide-запрос, факты с `below_floor: true` (__init__.py:1219-1231; `_below_floor` — __init__.py:929); по умолчанию `-in all` (__init__.py:1200-1206) | system_prompt_block с политикой поиска/записи; длинные описания схем инструментов |
| DSH | render: `- id: content (learnt: origin)` + hint; пусто → `memcue: no matching facts` (plugins/deepseek-harness/src/index.mjs:458-464). Структурно отбираются только `id`, `version?`, `content`, `origin` — `scope`, `created`, `expires` отброшены (index.mjs:255-274) | NOTE в system-prompt section; hints из `session-card` как user-message; доп. инструмент `memcue_sessions` |

Единственные места, где компактный вывод CLI раздувается обратно, — pretty-print в OpenCode и Pi (код: tools.ts:119,
pi tools.ts:71). По замеру #756 пять фактов — 1903 символа в 44 строках против 1006 в 6 строках компактной формы
([tool-rendering-756-2026-11.md](tool-rendering-756-2026-11.md), «Results»).

### 1.3. Что модель обязана вернуть при мутациях

- `correct`: `id` + новый текст + `expectedVersion` — версия из ранее увиденного результата поиска (код:
  plugins/opencode/src/tools.ts:74-82; plugins/pi/src/tools.ts:39-43; plugins/hermes/memcue/__init__.py:514-515;
  plugins/deepseek-harness/src/index.mjs:591; CLI — cmd/memcue/facts.go:393).
- `retire`: `id` + `reason` (одна строка ≤512 байт, без секретов — facts.go:459-461) + `expectedVersion`
  (tools.ts:86-95; __init__.py:510-515; index.mjs:626; facts.go:448-479).
- PostgreSQL требует версию всегда (код: facts.go:410-412, 462-464; __init__.py:1270-1272, 1283-1284;
  index.mjs:604, 633).
- Конфликт версий → перечитать и решить заново, никогда не replay (код: формулировки в
  plugins/opencode/src/instructions.ts, plugins/kimi-code/SYSTEM.md, plugins/claude-code/skills/memcue/SKILL.md).

### 1.4. Разрыв DSH с version — с оговоркой

На main render DSH не показывает `version` (код: index.mjs:458-464), а `memcue_correct`/`memcue_retire` требуют
`expected_version` (index.mjs:591, 626). При этом структурный output schema DSH поле `version` содержит
(index.mjs:449). Тело PR #770 фиксирует: «before this the model never saw the version, so
memcue_correct/memcue_retire could not be used from what it read» (внешний источник:
[PR #770](https://github.com/juev/memcue/pull/770)).

**Оговорка.** Показывает ли DSH-runtime (cordis) модели structured value помимо render, по коду этого репозитория не
установить; живой прогон DSH не выполнялся. Поэтому разрыв зафиксирован как наблюдение по render и как утверждение PR
#770, но **не** как подтверждённый дефект live-runtime: перед опорой на него в решении нужен прогон в живом DSH.

## 2. Метаданные, которые нужны memcue внутри процесса

Внутренний отбор использует данные, которые не покидают процесс и не обязаны покидать (код):

- `Hit = Fact + Stems + BM25` (internal/store/store.go:1499-1503); `Fact` несёт также `WriteID`, `Status`,
  `RetirementReason`, `RetirementKey`, `Author`, `Meta{Kind, Scope, Source, Evidence, Review, PromptVersion,
  Channel}` (store.go:122-149).
- Параметры `Filter{AllTerms, Kinds, Since, Today, Scopes, ScopePrefixes, Origins, ExcludePrefixes, KeepScopes}`
  (store.go:1505-1523); tie-break host → project → global → newer (internal/recall/search.go).
- Сканы `RepoScopes`/`OriginTiers` выполняются, только когда запрос называет repo (cmd/memcue/facts.go:672-684).
- Телеметрия `searchRecord` в search.log — только при `MEMCUE_SEARCH_LOG=1` (facts.go:819-841); `-session` идёт
  только туда (facts.go:649, 702-703) и нигде в production-логике бинаря не используется.
- Receipt nonce/SHA-256 транспорта (plugins/transport/transport.mjs) — модель видит только диагностику при сбое.
- Wide-запрос `_below_floor` в Hermes: наружу уходят только hint и served-факты с `below_floor: true`
  (__init__.py:1219-1231).
- Отбор pitfalls для session-card: `kind=pitfall`, scope репозитория, не истёк (cmd/memcue/session.go:289-299).

Кандидаты на сокращение model-facing полей с trade-offs (не решение): `created` дублирует дату `origin`, но `origin`
пуст вне проекта (facts.go:230-231, 285-294); `scope` нужен для оценки применимости при `widened` (facts.go:755), в
DSH уже отброшен; `hints` как массив vs одна строка — Hermes и DSH уже склеивают (код: __init__.py:1232-1234,
index.mjs:488-489).

### 2.1. Кто делает отбор: memcue или модель

Сегодня отбор делает memcue: FTS5 BM25, floor (`MinScore` 0.6, для запросов-сообщений `MessageFloor` 0.45 —
internal/recall/search.go:20, 26), лимит `-n 5` (facts.go:637) и widening (facts.go:692-700); модель видит только
отобранные ≤n фактов. Альтернатива — отдавать модели больше кандидатов (больший `-n`, `-min-score 0`) и переносить
отбор на неё. Цена альтернативы: payload растёт линейно с числом кандидатов (~404 Б/факт typical по замеру §3.2,
плюс pretty-print в OpenCode/Pi), а выигрыш в полноте не доказан — нужен отдельный retrieval-quality эксперимент:
сохраняется ли качество ответов, когда модель выбирает из широкой сети сама. Существующие данные на него не
отвечают: лимит 5 против 10 измерялся по полезной доле выдачи
([limit-default-425-2026-10.md](limit-default-425-2026-10.md)), below-floor довыдача — по поведению при пустом
ответе ([empty-answer-439-2026-10.md](empty-answer-439-2026-10.md),
[thin-answer-hint-2026-10.md](thin-answer-hint-2026-10.md)). Выбор здесь не делается.

## 3. Синтетический эксперимент: цена ответа search в байтах

Детерминированный эксперимент без модели, выполненный для этого документа на revision 933fe16.

### 3.1. Протокол (зафиксирован до измерений)

- **H1:** служебные байты (всё, кроме content) ≥25% ответа для типичных фактов и >50% для коротких.
- **H2:** существующий plain-вывод ≥25% меньше `-json` на 5 типичных фактах.
- **H3:** удаление ULID+version даёт ограниченную экономию (≤~46 Б/факт), а envelope и метаданные доминируют.
- **Baseline:** текущий `search -json`; бинарь собран из checkout 933fe16 (`go build -trimpath -ldflags "-X
  main.version=v0.41.3-exp-933fe16"`, go1.27.3 darwin/arm64). Штатный `bin/memcue` был v0.40.6-dirty и не подошёл.
- **Acceptance:** каждый сравниваемый формат кодирует заявленный набор полей; экономия ULID/version считается
  отдельно от экономии envelope; метрика — только UTF-8 байты stdout.
- **Ограничение метрики:** токены не измерены. В системе нет tokenizer'а (tiktoken/transformers/tokenizers не
  установлены), chars/4 не использовался. Все числа ниже — байты, не токены и не биллинг.

Методика: 25 синтетических фактов в базе строго вне репозитория (`MEMCUE_FACTS=/tmp/...`), классы — short ~47 Б
(10 шт), typical ~196 Б (10 шт), rule ~218 Б без expires (5 шт, kind rule); origin
`example.invalid/team/repo 2026-12-01`, scope `repo:example.invalid/team/repo`. Команды:
`memcue search -json -min-score 0 -n {1,5,10} <токен>` плюс plain-вариант. Альтернативные форматы выведены
детерминированно из сохранённого JSON скриптом; полная перекодировка совпала с сырым выводом бинаря байт-в-байт
(assert на всех 7 ответах). Артефакты — `/tmp/memcue-exp/`, в репозиторий не добавлялись.

Подтверждение форматов кодом: JSON — facts.go:843-869; формата `id@version scope content` в коде нет (grep по `@`
пуст) — существующий compact line это plain `ID ORIGIN | CONTENT` (facts.go:741), и он lossy (§1.1). `version` не
мусор: `correct -expected-version` — optimistic concurrency, обязателен для PostgreSQL (facts.go:393, 410);
валидаторы OpenCode/Pi требуют `version>=1` в ответе search (tools.ts:113-118, pi tools.ts:65-70). ULID нужен для `correct`/`retire`/
`history` (cmd/memcue/main.go:100-104).

### 3.2. Результаты (замер; n=5, линейность проверена на n=1 и n=10)

| Формат (набор полей) | short Б/факт | typical Б/факт | rule Б/факт | экономия vs JSON (typical) |
|---|---:|---:|---:|---:|
| текущий JSON (все поля) | 255 | 404 | 404 | — |
| plain `ID ORIGIN \| CONTENT` (существующий, lossy) | 114 | 263 | 285 | −35,0% |
| mini JSON `{facts:[{id,content}]}` | 98 | 247 | 270 | −38,9% |
| строки `id content` | 75 | 224 | 246 | −44,7% |
| строки `alias content` (маппинг alias→ULID вне payload) | 51 | 200 | 222 | −50,6% |

Абсолютные ответы (n=1/5/10): short 266/1277/2551 Б; typical 413/2020/4047 Б; rule 2018 Б (в классе 5 фактов,
единственный размер). Цена за факт от n не зависит.

Служебная доля JSON: 81,6% (short), 51,6% (typical), 45,9% (rule). Служебная часть — константа ~208,4 Б/факт при
данной длине origin/scope (short-n5 и typical-n5: ровно 1042 Б сервиса в обоих). Бюджет typical-n5 (2020 Б):
content 978 (48,4%), origin 235, scope 200, id 165, created 160, expires 110, version 55, обёртки `"content":""` 60,
запятые+envelope 57.

Предельная экономия ULID+version отдельно от envelope: JSON −46 Б/факт (`"id":"…26…"` 33 + `"version":1` 11 + 2
запятые) = −11,4% typical / −18,0% short; в plain −27 Б/факт. Метаданные origin+scope+created+expires = 141 Б/факт —
втрое больше. H1–H3 подтверждены.

### 3.3. Дополнительные находки

- HTML-escaping включён в `search -json` (invocation.go:260 `escape: true`; выключается только в migrate.go:144):
  каждый `&`, `<`, `>` в content стоит 6 Б. В фикстуре 2 факта с `&&` дали +20 Б на ответ (замер).
- `expires` опускается при пустом значении (omitempty, facts.go:851): rule-факты экономят 22 Б/факт (замер).
- Widened-поиск добавляет константно ~142 Б (`hints`+`widened`, facts.go:755 — расчёт из кода, в фикстуре не
  возникал).
- Envelope `{"facts":[…]}\n` — всего ~14 Б/ответ; стоимость — пофактовые поля, не обёртка.

### 3.4. Ограничения эксперимента

Контент синтетический (47/196/218 Б — выбранные параметры, не выборка из живой базы; живая база не читалась). Так как
служебная часть константна, доля обобщается формулой `1 − L/(L+208)` для данной длины origin/scope; реальные
repo-ключи короче или длиннее на десятки байт. Бэкенд — SQLite; транспорт server/PostgreSQL не измерялся. Версия
факта в фикстуре =1 (1 цифра); у исправленных фактов version длиннее на 1–2 Б. На CJK-контенте (UTF-8, 3 Б/символ)
абсолютные числа сдвинутся, формула доли сохранится.

## 4. Идентификаторы: ULID, op_id, device, HLC

### 4.1. Где живут идентификаторы и их инварианты

**Fact id (ULID).** Генерация — `ulid.New(ulid.Timestamp(s.now()), entropy)` (код: internal/store/store.go:734),
entropy — `ulid.LockedMonotonicReader` поверх `crypto/rand` (store.go:713-717), библиотека `oklog/ulid/v2 v2.1.2`
(go.mod:9). По исходнику библиотеки `Monotonic(rand, 0)` при неизменной миллисекунде увеличивает энтропию на
случайный шаг 1..MaxUint32 — id внутри одного процесса и одной мс строго возрастают и уникальны. Сервер тоже
генерирует fact id — для проигравшего текста при конкурентной правке и для `base_id` (internal/store/synced.go).

Инварианты id (код):

- Каноническая форма проверяется только на sync-границе: `ValidID` = `ulid.ParseStrict` + `u.String() == id`
  (synced.go:806-813); применяется в `Import` и при create на сервере. Локальный `Get` формат не проверяет — точное
  совпадение строки (store.go:1341-1353), префиксного разрешения нет нигде.
- Текстовая история: файл на факт, имя = id, шардирование по **последнему** символу (internal/store/text.go:17-18,
  44-46), валидация ровно 26 символов `[0-9A-Z]` (internal/store/textstore.go:535-549).
- Неизменность: «a fact is a chain of versions under one ULID» (store.go:4). Единственное исключение — `ReissueID`
  (ниже).
- Порядок: ULID лексикографически сортируем по времени; `ORDER BY id` используется как порядок создания
  (store.go:1369), монотонная энтропия даёт порядок внутри мс (store.go:713-716).

**op_id.** `Change.OpID` идентифицирует запись для retry (internal/store/registers.go:44); генерация — тоже ULID
через `newOpID` (synced.go:188-190). Дедупликация на сервере: таблица `ops(op_id PRIMARY KEY, result)`
(synced.go:52-55), повтор получает сохранённый ответ; `RefusedNotFound` не запоминается (synced.go:417-422).
Outbox реплики: `op_id TEXT UNIQUE` (synced.go:57-66).

**device id.** 16 строчных hex = 64 бита, `crypto/rand` (internal/hlc/hlc.go:19-20, 111-117). Входит в каждый
HLC-штамп фиксированной ширины `MMM…-CCCCC-DEVICE` (13+5+16 символов) с порядком millis→counter→device
(hlc.go:44-62); clock персистится в базе и разделяется процессами машины (synced.go:192-205).

**id_taken и ReissueID.** `ErrIDTaken` возникает, только когда create приходит на существующий id с **другим**
`Created` (registers.go:89-90) — то есть это именно коллизия ULID двух разных фактов. Сервер отвечает
`RefusedIDTaken = "id_taken"` (synced.go:77) и запоминает ответ. Syncer реплики на `id_taken` вызывает `ReissueID`
(internal/replica/syncer.go:239-243): факту, чей create ещё в outbox (предусловие — synced.go:938-939), выдаётся
новый ULID и новые op_id для всех записей outbox, локальная строка пересобирается (synced.go:900-971). Спека:
[docs/specs/sync-server.md](../specs/sync-server.md), R4, R9.

**Модель-facing поверхность id.** Модель видит полный 26-символьный ULID в plain-search (facts.go:741),
`search -json` (facts.go:843-869), выводе `add` (facts.go:245), `correct/retire/reopen` (facts.go:443, 476, 496),
`history` (cmd/memcue/history.go:36). Session-card/pitfalls-снимки id не содержат — только content
(session.go:295-299).

### 4.2. Вероятность коллизий: формула и таблица

Формула (расчёт, значения проверены численно): `P(N, b) ≈ 1 − exp(−N(N−1)/(2·2^b))`; N₅₀ ≈ 1.1774·2^(b/2).
Реалистичные N: живые базы ~2 855 фактов
([search-floor-2026-10.md](search-floor-2026-10.md)) и ~4 696
([git-growth-530-2026-10.md](git-growth-530-2026-10.md); 4 731 там — синтетическая репродукция этой базы), то есть
сегодня порядок N≈5·10³; 10⁵–10⁶ — запас.

| бит (base32-символов) | N=10³ | N=10⁵ | N=10⁶ | N₅₀ |
|---|---:|---:|---:|---:|
| 32 (7) | 1.2e-04 | **6.9e-01** | ~1 | 7.7e4 |
| 40 (8) | 4.5e-07 | 4.5e-03 | 3.7e-01 | 1.2e6 |
| 48 (10) | 1.8e-09 | 1.8e-05 | 1.8e-03 | 2.0e7 |
| 64 (13) | 2.7e-14 | 2.7e-10 | 2.7e-08 | 5.1e9 |
| 80 (16) | 4.1e-19 | 4.1e-15 | 4.1e-13 | 1.3e12 |
| 128 (26) | 1.5e-33 | 1.5e-29 | 1.5e-27 | 2.2e19 |

ULID по спецификации — 48 бит времени + 80 бит случайности (внешний источник:
[github.com/ulid/spec](https://github.com/ulid/spec), обращение 2026-12-01). Домен коллизии полного id — **одна
миллисекунда**: k id в одной мс дают P = k(k−1)/2 / 2⁸⁰; k=2 → 8.3e-25, k=1000 → 4.1e-19 (расчёт). Этим оправдан
существующий «почти никогда не срабатывающий» путь `id_taken`→`ReissueID`. Агрегатный риск коллизии за жизнь базы
здесь не вычислялся: он требует модели write-rate (сколько id приходится на одну миллисекунду за всё время работы),
которой в этом исследовании нет. Device id (64 бита): при 10⁴ устройств
P=2.7e-12 — достаточно; укороченный 16-битный префикс устройства непригоден (P=0.50 уже при 300 устройствах,
расчёт).

Суффикс ULID — чисто случайная часть (первые ~10 символов — время и у всех фактов периода одинаковы,
text.go:17-18). Уникальность k-символьного суффикса по всей базе (расчёт): 8 символов (40 бит): N=5·10³ → 1.1e-05,
N=10⁵ → 4.5e-03; 10 символов (50 бит): 1.1e-08 и 4.4e-06.

### 4.3. Варианты сокращения идентификатора

**(а) ULID в storage/wire, короткое представление только для модели.** Префикс ULID бесполезен (это время);
сокращать можно до **суффикса** (8–10 случайных символов) с разрешением «уникальный суффикс → ULID» по образцу git.
Требует нового резолвера (сейчас точное совпадение, store.go:1348) и поведения при неоднозначности: только отказ —
молчаливый выбор недопустим, это мутация чужого факта. Плюсы: нулевая миграция. Минусы: уникальность суффикса —
свойство состояния базы, а не инвариант (растёт с N); id в старых транскриптах может стать неоднозначным.

**(б) Session-scoped aliases (m1, m2…).** Каждый вызов CLI — отдельный процесс, mapping alias→ULID обязан жить на
диске или в daemon; прецедент — `written.json` в Hermes-плагине и существующий `-session` у search (facts.go:649).
Детерминированный алиас (порядковый номер в выдаче) ломается вторым search в той же сессии — переиспользование «m1»
даёт тихую мутацию не того факта, худший failure mode для памяти. Stateful-вариант требует namespace по сессии,
политики истечения и ответа, что видит модель после compaction. Главное преимущество полного ULID — исчерпывающая
проверка: либо ровно один факт, либо ошибка; алиас это свойство теряет.

**(в) Короткие глобальные random id с серверной координацией.** Противоречит offline-first: записи никогда не ждут
сеть, id чеканится локально (store.go:734; спека R1/R3). Координация возможна только пост-фактум — это ровно
существующий `id_taken`→`ReissueID`. При 40–48 битах коллизии перестают быть экзотикой (4.5e-03…1.8e-05 за жизнь
базы при 10⁵), и путь ReissueID становится рутиной. Критично: после reissue модель, держащая старый id, попадает
`Get(X)` на факт-победитель коллизии — correct уйдёт не туда; `-expected-version` смягчает, только если версии
различаются. Сегодня коллизия полного ULID возможна только внутри одной миллисекунды (§4.2: k=2 → 8.3e-25); при
коротких id коллизии становятся событием с частотой из таблицы §4.2, и этот риск реален. **Переменная длина** дополнительно ломает
каноническую валидацию (synced.go:806-813), фиксированные 26 символов в путях файлов (textstore.go:539-549),
шардирование по последнему символу (text.go:45), лексикографический порядок = порядок времени (store.go:1369) и
требует переименования всех файлов текстовой истории в git — миграция формата, а не представления.

**(г) Content hash / device+counter.** Content hash ломает модель «цепочка версий под одним ULID» (store.go:4):
correct меняет content → новый id → обрыв истории и всех ссылок; hash уже используется как *отдельный* ключ
дедупликации retired-фактов (store.go:800-803) — он годится для dedup, не для identity. Device+counter — это
фактически существующий HLC-штамп (36 символов: 13+дефис+5+дефис+16, hlc.go:44-50): длиннее ULID, выигрыша нет; укорочение device-части
возвращает birthday-риск на устройства (§4.2).

### 4.4. Какой идентификатор модель использует для correct/retire

Канонический полный ULID + caller-observed version, полученные из search **в текущем контекстном окне**. Из кода: id
неизменен за всю жизнь факта (store.go:4), единственная мутация identity — ReissueID до первого ack
(synced.go:900-904), срабатывающий только при коллизии ULID в одной миллисекунде (§4.2); version — токен оптимистичной конкуренции (facts.go:429-431, `ErrChanged`
store.go:165-166, обязателен под PostgreSQL facts.go:410-412). Skill уже предписывает именно это: «Find the fact
first; search prints IDs» и «never fetch latest immediately before writing to conceal a stale decision»
(plugins/claude-code/skills/memcue/SKILL.md). После compaction/restart id из старого контекста формально ещё валиден,
но version могла устареть; перед новой мутацией нужен повторный search и новое решение по прочитанному. При
нескольких одновременных сессиях конкуренцию разрешает version-check (проигравший получает `ErrChanged`,
cmd/memcue/repair3_version_test.go), а не id. Любая схема сокращения обязана резолвиться в полный ULID **до**
мутации: короткая форма — представление, не identity.

## 5. Удалённые факты: tombstone, reason, key и version

### 5.1. Что хранится в каждом backend

- **Local SQLite (append-only, синхронизация через git).** Строки никогда не удаляются и не переписываются
  (store.go:4-7); PK `(id, version)`; retired-версия — обычная строка со `status='retired'`, `retirement_reason`,
  `retirement_key` (колонки добавлены миграцией, store.go:374-375). `RetireWithReason` пишет reason и key в ту же
  версию, что и смену статуса (store.go:1069-1101).
- **Text history (JSONL + SQLite-кэш).** Одна строка JSON на версию; `retirement_reason`/`retirement_key` — поля с
  `omitempty` (text.go:39-40). Семантика идентична SQLite — файлы каноничны, кэш производный.
- **PostgreSQL.** Одна строка на факт, истории нет (postgres.go:27-30); `payload jsonb` включает
  `retirement_reason`/`retirement_key`; retired-факт имеет `terms=[]` (postgres_native.go:99-104), вне GIN-индекса
  (postgres.go:52), но **считается в лимитах** 100k фактов / 64 MiB — `count(*)` без фильтра `active`
  (postgres_native.go:87-92).
- **Server/replica (synced).** Одна строка на факт + `sync_rows` со штампами регистров. Retirement — LWW-регистр
  `status` (registers.go:13-23); reason и key едут внутри того же change с тем же штампом (registers.go:112-114;
  спека R11). На проводе `Row` несёт `retirement_reason`/`retirement_key` (internal/server/server.go:46-47);
  `author`, `evidence`, `review`, `channel`, `write_id`, `prompt_version` на провод не идут (спека
  [sync-server.md](../specs/sync-server.md)).

### 5.2. Семантика version по backend'ам

| Backend | Что такое version | Участвует в проверке? |
|---|---|---|
| Local SQLite / text | Позиция в цепочке версий; **перенумеровывается при merge** (merge.go:144-146) | Optimistic-concurrency token: `expected` в Correct/Retire → `ErrChanged` (store.go:165-166); display (`v%d`) |
| PostgreSQL | Счётчик версий факта; истории нет | **Обязательный** token: без `-expected-version` correct/retire отклоняются (facts.go:410, 462) + row-level `UPDATE ... WHERE version=$2-1` → `ErrChanged` (postgres_native.go:76-84). Не merge position |
| Server/replica | Счётчик изменений регистров (`Version++` при любом принятом change, registers.go:119-121) | На проводе и на сервере — **ни в какой проверке**: сервер решает по HLC-штампам (registers.go:106-118; спека: «counts changes for display and takes part in no check»). Локально на replica `syncWrite` проверяет `expected`, если передан (synced.go:291-355) |

Следствие (код): локальный `version` как concurrency token хрупок через границу машин — merge с расхождением
перенумеровывает хвост (merge.go:126-147), и `-expected-version`, снятый до merge, даст `ErrChanged`, хотя «своя»
версия могла остаться текущей. Отдельно `content_version` помечает последнюю смену текста (registers.go:122-124,
synced.go:973-985) — задел под server-side dream (R11); потребителей в коде на этой revision нет, только тесты
(наблюдение: фактически мёртвое поле).

### 5.3. Какие задачи решают tombstone и reason

1. **Синхронизация удаления.** В git-merge и в server/replica удаление обязано быть данными: union-merge воскресит
   физически удалённые строки (merge.go:56-68), а в synced-протоколе нет delete-операции — retired и есть delete
   (спека R7). Replica с create в outbox пересоздаст факт; реплики, не получившие удаление, расходятся навсегда
   (`ApplyRows` только upsert'ит, synced.go:626).
2. **Защита от повторного добавления.** Единственный дубликат-гвард в системе — против *retired*-совпадений:
   `checkRetiredMatch` отказывает в добавлении факта с точным совпадением текста в том же scope (store.go:781-798).
   `retirement_key = sha256(len(scope):scope + content)` (store.go:800-803) привязывает причину к снимку
   «scope+текст»: конкурентная коррекция, переписавшая текст retired-факта, не наследует гвард. Для двух
   «забывающих» причин (`User requested forgetting.`, `The built-in memory tool removed the mirrored note.`) ошибка
   намеренно **не** раскрывает ни id, ни текст, ни причину — privacy-контракт, зафиксированный тестом
   (store.go:805-808, cmd/memcue/retirement_reason_test.go).
3. **Аудит/восстановление.** `history` показывает причину (history.go:35-48); `reopen` (`Restore`,
   store.go:1030-1046) добавляет версию `active` и очищает reason/key.
4. **Канал инструкций модели.** Reason — текст, который модель получает в момент конфликта и по которому решает
   (sessionNote, session.go:36).

Масштаб явления (замер из проектной документации, одна реальная база, октябрь 2026):
[pull-hermes-010-2026-10.md](pull-hermes-010-2026-10.md) — 837 id, из них 452 retired (54%), 2288 версий. Накладные
(расчёт): reason ≤512 Б + key 64 hex ≈ до ~620 Б на retired-факт.

Потери при hard delete по backend'ам: **local/text** — невозможен концептуально (воскрешение через merge; textstore
пересоздаст удалённый JSONL из кэша при следующем open). **PostgreSQL** — технически возможен (single authority):
теряются гвард, reopen и аудит причины; retired-строки перестают есть лимит. **Server/replica** — требует нового
delete-протокола с подтверждением доставки всем репликам (сервер не знает `last_seq` реплик), то есть заново
изобретает tombstone.

### 5.4. Варианты (без выбора)

- **A. Сохранить как есть.** R7-сходимость, гвард с privacy-эскалацией, reopen, аудит; ноль миграций. Минусы:
  retired-строки копятся бессрочно и в PG едят лимит; reason+key ездят по проводу в каждом `Changes`-ответе для
  retired-строк (server.go:46-47).
- **B. Отделить внутреннее от модели (display-only).** Хранение и протокол не меняются; чистится model-facing:
  `retirement_key` модели не нужен никогда — он утекает только через `history -json` (полный дамп `Fact`,
  history.go:32-34). Убрать оттуда — display-правка без миграций. Риск: неизвестные внешние потребители полного
  `history -json`.
- **C. Упростить: убрать reason/key, оставить голый status=retired.** Ломается privacy-эскалация «forgotten»
  (невозможно отличить без reason), текст гварда деградирует, `history` теряет «почему», спека R11 переписывается.
  Выигрыш ~600 Б на retired-факт. Промежуточный подвариант — оставить reason, убрать только key (гвард по точному
  scope+content уже есть как legacy-fallback, store.go:788) — теряется защита от наследования гварда конкурентной
  коррекцией.
- **D. Hard delete там, где он безопасен: PostgreSQL + retention-окно.** PG — single authority: `DELETE`
  retired-строк старше N дней ничего не воскрешает. Теряется после окна: гвард (пере-добавление забытого становится
  молча возможным — включая «User requested forgetting»), reopen, аудит. Альтернатива без удаления — считать лимиты
  по `active` (одна правка запроса, postgres_native.go:87-92).
- **E. GC tombstone по подтверждению реплик (только synced).** Реплика шлёт свой `last_seq`, сервер hard-удаляет
  retired-строки с `seq < min(replica seq)`. Новый протокол и состояние; git-local базы вне охвата (offline-машина с
  коррекцией до retire воскресит факт через merge — кейс `correctionLast`, merge.go:198).

## 6. Повторная выдача фактов

### 6.1. Текущее поведение

В явном канале `memcue search` нет никакой дедупликации: каждый поиск возвращает полные тела фактов; `-session`
используется только для поискового лога (facts.go:649, 702-703, 819-841). Флагов `known`/`exclude`/digest нет
(facts.go:637-650). Per-session delivered-set существует только в автоматическом канале pitfalls и только в
адаптерах (register.js:10-15, memcue.py:309, extension.ts:34), не в бинаре. Tool-result поиска — середина растущего
контекста: повторное тело не ломает кэш-префикс, но оплачивается на каждом следующем шаге как input или cache-read;
принятая в проекте метрика биллинга — `tokens.input + tokens.cache.read` шага после tool-result
([tool-rendering-756-2026-11.md](tool-rendering-756-2026-11.md), «Metric»).

### 6.2. Точные выводы #851

Из [hermes-ranked-search-repeat-851.md](hermes-ranked-search-repeat-851.md) (живое окно Hermes, 7 дней,
транскрипт-реплей):

- **Decision: keep explicit `memcue_search` unchanged.** Safely removable bytes in a retained model context were not
  established.
- 950 уникальных доставок, 91 повтор ID; **0 байт** same-args retained-кандидатов; 54 повтора при **изменённом**
  запросе = 19 597 байт тел (5,68% от 345 083); 6 «identical retries» оказались клонами receipt'ов.
- Каветы автора: active-флаг — снимок на момент инспекции, не то, что видела модель; байты тел ≠ токены, кэш и
  биллинг; changed-query повтор может быть важной частью самостоятельно интерпретируемого ответа.

### 6.3. Точные выводы #756 и его откат

Из [tool-rendering-756-2026-11.md](tool-rendering-756-2026-11.md) и
[tool-rendering-756-quality-2026-11.md](tool-rendering-756-quality-2026-11.md) (OpenCode 2.3.0):

- Компактный рендеринг (одна строка на факт `id@version scope YYYY-MM-DD content` + trailer): tool result 1903
  символа/44 строки → 1006/6 (−47%); шаг после tool result 6912 → 6576 токенов (−336, −4,9%).
- Качество на 9 задачах: 45/45 полных баллов в обоих плечах (blind judge), все correct/retire прошли детерминированные
  проверки. Это ceiling, не доказательство равенства на более сложных задачах или слабых моделях.
- Побочная находка: модель меняла память без запроса в 5/10 сессий `stale` в обоих плечах — не вызвано рендерингом
  (заведено как #771, closed).

**Откат.** Compact rendering откачен коммитом `1359a6d` «revert(plugins): drop the compact search line (#756)»:
`render.mjs` и conformance-векторы удалены, `memcue-transport` их больше не несёт (код: plugins/transport/ на
933fe16). **Причина отката в доступных источниках не зафиксирована**: сообщение коммита называет только состав
реверта, issue #756 и PR #770 причину не содержат (проверено через `gh`, 2026-12-01). Не утверждается, что причина
не связана с качеством, — её просто нет в источниках.

**Важно не путать форматы.** Существующий plain-формат (`ID ORIGIN | CONTENT`, facts.go:741) — lossy: схлопывает
переводы строк и повторные пробелы (§1.1), не несёт `version` и даты записи в явном поле. Компактный формат #756
(`id@version scope YYYY-MM-DD content` + trailer) в коде на main отсутствует. Plain ≠ compact #756; предложение
«использовать существующий plain» не является возвратом к #756 и ломает expected-version flow, пока формат не
расширят.

## 7. Server mode и Tailscale

### 7.1. Топология и обязательные свойства

Один `memcue server` держит общую базу в SQLite и слушает порт 80 своей tailnet-ноды через `tsnet.Listen` — plain
HTTP поверх WireGuard tailnet'а, портов хоста не открывает (cmd/memcue/server.go:20-21,
internal/tailnet/listen.go:58). На каждой машине один helper (`connect serve`) владеет tailnet-идентичностью и гоняет
синк реплики; все CLI-команды читают и пишут только локальный файл реплики
`$XDG_STATE_HOME/memcue/server-<name>/replica.db` (internal/replica/replica.go:41-54, cmd/memcue/base.go:69-70).

Обязательные свойства (код и [docs/specs/sync-server.md](../specs/sync-server.md)):

- **Offline reads/writes (R1, R3).** CLI в server mode открывает только реплику (base.go:69-70); запись —
  `syncWrite`: изменённые регистры становятся Change со штампом общего HLC и кладутся в outbox в той же транзакции
  (synced.go:291-364). Поиск работает по локальному FTS-индексу.
- **Multi-writer, field-level HLC merge (R5).** Шесть регистров (content, kind, scope, expires, status, origin),
  LWW по штампу на регистр; порядок доставки не влияет на результат (registers.go:78-126). HLC: миллисекунды +
  счётчик + device, fixed-width строка (hlc.go:44-50).
- **Concurrent content → loser-fact (R6)** и **retire-vs-correct (R7)**: проигравший текст становится новым фактом
  со ссылкой `loser_of` (synced.go, registers.go:96-104).
- **op_id idempotency (R4)** и **outbox** — §4.1.
- **Long poll (R2).** `GET /v1/changes?since&wait&limit` отвечает сразу при наличии изменений; ожидание просыпается
  по commit этого процесса или чужого — по `PRAGMA data_version` с тиком 100 мс (internal/server/server.go:153-160,
  synced.go:894-898). Helper ждёт 25 с (syncer.go:56) + slack 5 с (replica.go:82-98).
- **ACL (R13).** Прикладной авторизации нет: доступ = tailnet ACL на порт 80; сервер лишь логирует клиента через
  `WhoIs` (listen.go:68-79). Сознательное упрощение — ноль кода ACL в memcue и ноль защиты внутри tailnet'а.
- **Helper lifecycle (R10).** Ownership через `flock` на `owner.lock` (internal/tailnet/helper.go:211-225); выход
  после 15 мин без control-соединения (internal/tailnet/node.go:18-26); пересоздание реплики при смене `base_id`
  или откате сервера — `ResetReplica` с сохранением outbox (synced.go:723).

### 7.2. Где концентрируется сложность

LOC, production/test посчитаны раздельно (`wc -l` по checkout 933fe16, наборы файлов указаны полностью;
ограничение метрики — ниже):

| Файлы | prod | test |
|---|---:|---:|
| `internal/hlc/hlc.go` + `internal/store/registers.go`; тесты `hlc_test.go` + `registers_test.go` | 391 | 331 |
| `internal/store/synced.go`; тест `synced_test.go` | 985 | 553 |
| `internal/server` + `internal/replica` (все `.go`) | 803 | 844 |
| CLI server mode: `cmd/memcue/{server,server_mode,migrate_server}.go`; тесты `{server_mode,migrate_server,server_helper}_test.go` | 427 | 484 |
| `internal/tailnet`: production `.go`, кроме `research703.go`; все `_test.go` | 1223 | 3030 |
| PostgreSQL: `internal/store/postgres{,_native,_copy,_search}.go` (+ `_test.go`) | 1077 | 720 |
| Text history: `internal/store/{textstore,text,merge}.go`; тесты `{textstore,text,textsync,merge,merge_order}_test.go` | 1405 | 1310 |

Выводы из распределения:

1. **Сам merge-алгоритм мал**: HLC-часы и LWW-регистры с loser-fact — 391 строка production (`hlc.go` +
   `registers.go`); property «применение идемпотентно и не зависит от порядка» проверяется одной функцией
   `ApplyChange`, общей для сервера и реплики (спека). Остальное в `synced.go` (985) — роли, outbox, ops и
   пересылка, а не само правило слияния.
2. **Сложность концентрируется в жизненном цикле helper'а, а не в синке**: 3030 строк тестов на 1223 production
   (2.5x) — самая высокая плотность тестов в зоне. Каждый кусок привязан к инциденту или угрозе (#777 — диск, #718 —
   два плагина с разными релизами, #697 — netmap под Go 1.27).
3. **Третий источник — сосуществование трёх backend'ов** (text+git, PostgreSQL, server mode), каждый со своей
   матрицей команд. Спека прямо фиксирует: «PostgreSQL backend и text history остаются, unused in server mode» —
   это решение, а не случайность.
4. **Эксплуатационные бородавки (код):** таблица `ops` на сервере растёт без ограничений (в synced.go нет
   `DELETE FROM ops`); изменение, отклонённое как `malformed`, остаётся в outbox и пересылается после каждого
   рестарта helper'а (in-memory `rejected` map, internal/replica/syncer.go:44-52); `not_found` ретраится каждую
   минуту бессрочно (syncer.go:244-245).

Ограничение метрики LOC: строки не считают стоимость инвариантов (convergence, idempotency), миграций схемы и
failure modes; тестовые строки раздуты fault-injection фикстурами. Поэтому «переусложнено» по LOC не выводится —
сравнение ниже по требованиям.

### 7.3. Сравнение вариантов топологии

Источник латентностей — [daemon-703-2026-11.md](daemon-703-2026-11.md) (10k синтетических фактов, Mac→loffe через
tailnet, RTT 85 мс).

- **A. Текущий offline-replica режим.** Сохраняет всё: offline reads/writes, доставку по long poll (цель R2 —
  «about one second end to end», sync-server.md:24; в этом исследовании не измерялась), multi-writer без
  конфликтов, идемпотентность, ACL=tailnet. Цена: весь стек. Из рассмотренных локальных упрощений — замена long poll
  на interval poll и удаление мёртвого `ContentVersion`. Числа 0.23 с и 1.27 с из daemon-703 относятся к прототипу
  доставки на PostgreSQL (LISTEN/NOTIFY против poll раз в 2 с), а не к текущему long poll server mode, и
  before/after для него не показывают.
- **B. Центральный сервер без локальных offline-записей (thin client).** Удаляются `internal/replica` целиком (469
  prod) и `internal/hlc` + `registers.go` (391 prod), а из `synced.go` — outbox, ReissueID/ResetReplica и клиентская
  часть (точная доля не выделялась: файл смешивает роли реплики и сервера). Теряется R1/R3 полностью: каждый
  search/session-start платит tailnet RTT — замер: новое PG-соединение 415-440 мс, search 767 мс, session-start
  862 мс, pre-command 1184 мс (daemon-703). Это ровно та конфигурация, от которой ушли к replica mode.
- **C. PostgreSQL через Tailscale (существующий backend).** Уже реализован; тоже без offline-записей (4-секундный
  deadline, base.go:72-73). Сохраняет единственный авторитетный источник и server-side search. Удаление server mode
  в пользу PG освобождает sync-стек по таблице §7.2 (`synced.go` + `internal/server` + `internal/replica` +
  `internal/hlc` + `registers.go` — 2179 prod), но tailnet helper (1223 prod) остаётся — он нужен embedded-режиму
  PG. Дополнительно PG требует отдельной СУБД, ролей, TLS, логических бэкапов
  ([docs/remote-backends.md](../remote-backends.md)).
- **D. Прежний Git/text merge.** Сохраняет offline writes и multi-writer через union-merge с перенумерацией
  (merge.go:14-26), ноль демонов. Не сохраняет целевую доставку ~1 с (синк — периодический git pull/push), one-row-per-fact
  семантику, быстрый session-start (289 мс на 10k фактов — daemon-703), согласованные часы между машинами.
- **E. Одноузловое хранение + бэкапы.** Удаляется всё синхронизационное. Теряется само требование multi-machine —
  это отказ от требования, а не упрощение его реализации.

### 7.4. Минимальный безопасный путь упрощения без потери offline-записей

Offline-записи + multi-writer требуют локальной очереди (outbox), идемпотентности применения (op_id) и правила
разрешения конфликтов; текущая реализация использует HLC LWW. Автономная доставка примерно за секунду без действия
пользователя добавляет фоновый процесс. По точным наборам таблицы §7.2 эти механизмы — `synced.go` +
`internal/server` + `internal/replica` + `internal/hlc` + `registers.go`, суммарно 2179 строк production; в
рассмотренных вариантах они сохраняются, пока сохраняются эти требования. Сокращается периферия:

1. Удалить PostgreSQL backend, если флот полностью на server mode (открытое решение): минус ~1077 prod LOC +
   DSN-ветка helper'а. Helper остаётся — он нужен server mode.
2. Удалить мёртвый `ContentVersion` (метод + запись колонки); саму колонку можно оставить, перестав писать.
3. Гигиена без смены архитектуры: prune таблицы `ops` по возрасту; вытеснение `malformed`-записей из outbox после N
   отказов.
4. Не трогать: long poll — замена на interval poll меняет доставку с реакции на commit
   (цель R2 «about one second», sync-server.md:24) на период опроса и добавляет постоянный трафик; merge-алгоритм,
   helper lifecycle (удаление лог-троттлинга или watchdog'а возвращает #777/#718-класс отказов), R9/ReissueID.
5. Не считать упрощением перенос sync в отдельный демон или serving reads через сокет: замер показал выигрыш
   10-25 мс при новом протоколе (daemon-703) — уже отвергнуто в пользу прямого чтения файла реплики.

Если когда-либо будет принято решение «offline-записи не нужны» — тогда вариант B удаляет merge-ядро целиком; это
единственный сценарий, где исчезает существенная часть кода, и он же единственный, который ломает R1/R3.

## 8. Неслитая ветка origin/hermes/search-novelty

Ветка `origin/hermes/search-novelty` стоит ровно на исследованной revision (merge-base с main =
`933fe1619ced623f61547b8ac4737feeddfcc238`) и содержит пять коммитов, **не входящих в main** (на 2026-12-01). Все
результаты ниже цитируются как результаты ветки, а не main; ссылки — GitHub permalinks по SHA.

| SHA | Коммит |
|---|---|
| `e3543759a001f65838ff9bcfdddb539659be397d` | docs(research): compare novel results on repeated searches |
| `3795f9628474f0b5cbb6241f0bcbc632ef0c968a` | docs(research): check search-result delivery and controlled retries |
| `0309a757052652f8617d56796284bcffb35b79db` | docs(research): verify compaction and native resume delivery |
| `da0cc2be49f51636721db0fed05c9dfe86294c47` | docs(research): test short fact references and selective metadata |
| `a764adca7a7e4dfa7a859a1631c95dccb168e93c` | docs(research): test short persistent IDs under replica sync |

Документы ветки (permalinks на tip `a764adc`):

- [search-novelty-855.md](https://github.com/juev/memcue/blob/a764adca7a7e4dfa7a859a1631c95dccb168e93c/docs/research/search-novelty-855.md) —
  replay Baseline/Drop-only/Backfill на 29 синтетических вызовах. Backfill («select unseen before limit») дал
  −27,8% байт тел и +6 полезных версий на нарочито repeat-heavy сценарии; решение автора: **подавление по умолчанию
  не включать**; «Do not make the model track an exclusion list»; `-session` — телеметрия, не доставка.
- [search-novelty-delivery-855.md](https://github.com/juev/memcue/blob/a764adca7a7e4dfa7a859a1631c95dccb168e93c/docs/research/search-novelty-delivery-855.md) —
  wire-проверки на живых клиентах со scripted loopback endpoint: Hermes context-replacement → 0 receipt'ов; ручная
  compaction → 2→1 receipt (compaction удаляет лишь часть); Claude `--resume` → 1→1, усечённый receipt присутствует
  без полного факта. Пилот gpt-4.1-mini: 2/6 vs 2/6 правильных, input-токены 1841 vs 2079 (backfill дороже), вердикт
  **inconclusive**. Контролируемый retry: backfill доставил unseen-код → правильный ответ (INDIGO) там, где baseline
  повторил и ответил UNKNOWN.
- [search-novelty-refs-855.md](https://github.com/juev/memcue/blob/a764adca7a7e4dfa7a859a1631c95dccb168e93c/docs/research/search-novelty-refs-855.md) —
  короткие ссылки: `ref+content` без метаданных — 2/6 правильных (потеряны scope/date, 4 safe abstentions);
  selective metadata — 6/6 и −30,6% input-токенов; resolver ref→(id,version) со stale-отказами работает офлайн;
  namespace allocation через рестарты не квалифицирован.
- [short-id-sync-855.md](https://github.com/juev/memcue/blob/a764adca7a7e4dfa7a859a1631c95dccb168e93c/docs/research/short-id-sync-855.md) —
  prefix+counter ID небезопасны под clone/restore: переиспользованный ключ именует другой факт, и retirement по
  старому ключу на другой реплике retired чужой факт. Concurrent corrections дают две версии `2` с разным текстом —
  id@version не глобальный content-handle под sync.

Связь с этим документом: ветка закрывает механику селекторов повторной выдачи (§6), wire-доставку, пилот модели,
короткие ссылки и короткие ID под sync — то есть часть открытых вопросов §9. Её скрипты здесь не запускались;
выводы цитируются как зафиксированные авторами. Решение о мерже или продолжении ветки — за пользователем.

## 9. Ограничения и открытые вопросы

Ограничения:

- Живая база фактов, транскрипты и model calls не использовались; все живые числа — цитаты из существующих отчётов
  (#851, #756, daemon-703) с их собственными каветами.
- Токены нигде не измерены: tokenizer в системе отсутствует; все «стоимости» — UTF-8 байты или цитированные
  замеры. Байты → токены зависят от модели.
- Эксперимент §3 — один синтетический fixture, один backend (SQLite), версия факта =1.
- Вывод о DSH-version gap опирается на render (index.mjs:458-464) и тело PR #770; поведение DSH-runtime не
  проверялось вживую (§1.4).
- Причина реверта #756 не записана ни в репозитории, ни в issue/PR (проверено `gh pr view 770`, `gh issue view 756`,
  2026-12-01).
- Документы ветки `hermes/search-novelty` не в main; их скрипты не запускались.
- Поведение automatic compaction у реальных summarizer'ов, subagent-контексты с общим session-id, provider
  cache-pricing конкретных провайдеров не проверялись.
- Вывод «hard delete невозможен в synced без нового протокола» — следствие чтения кода (outbox-replay, отсутствие
  delete-op), а не эксперимента.

Открытые вопросы (решения за пользователем):

1. Цель сокращения — токены модели или размер wire/storage? Id — ~8,2% байт JSON-ответа для typical/rule (165/2020)
   и ~13% для short (165/1277) (замер §3.2); content доминирует.
2. Какие поля реально нужны модели на read-пути (против текста sessionNote «each says where and when it was learnt»,
   session.go:26); должен ли expected-version работать на всех хостах.
3. Допустим ли stateful резолвер коротких id (daemon/disk) или нужен stateless суффикс с git-подобным отказом при
   неоднозначности; приемлемый failure mode — только отказ.
4. Нужны ли гвард/reopen/аудит retired-фактов бессрочно, или достаточно окна (варианты D/E с явным сроком);
   является ли privacy-контракт «forgotten» обязательным — главный аргумент против варианта C.
5. PG-лимит: считать retired-строки в 100k/64MiB (сейчас считаются) или перейти на active-only вместо удаления.
6. Судьба `content_version`: реализовать server-side dream (R11) или удалить поле из `sync_rows`.
7. Есть ли пользователи PostgreSQL backend вне этого флота — определяет, доступен ли шаг 1 из §7.4.
8. Подавление повторов: #851 (0 байт eligible) и пилот ветки #855 (inconclusive, backfill дороже по токенам) — против
   включения по умолчанию; backfill на replay (−27,8% байт, +6 полезных версий) — за продолжение исследования.
   Судьба ветки `hermes/search-novelty` — отдельное решение.
9. Форма выдачи (selective metadata / compact line) как альтернатива подавлению: измеренные −30,6% (ветка #855) и
   −4,9% (#756) input-токенов; отношение к откаченному #756 и к незаписанной причине реверта — открыто.
10. Судьба рудиментов: `-session` search (только лог), неиспользуемый `SessionID` в session-start payload — либо
    задействовать как generation-сигнал для будущего протокола, либо удалить; сейчас они создают ложное впечатление
    существующей дедупликации.
11. Чинить ли край `Retire()` без reason по уже retired-факту: пишет версию с пустым reason, но унаследованным key
    (store.go:1092-1100), такая строка невалидна по `validRetirementMetadata` и уронит будущий `migrate -server`.
    Из CLI недостижимо (reason обязателен, facts.go:456-461), reason-less `Retire` зовут только тесты.

## Решение

Никакого решения и никакого изменения реализации этот документ не фиксирует и не предполагает. Код, тесты, схемы и
протоколы не менялись; эксперимент §3 выполнен на синтетической базе вне репозитория. Все варианты (§4.3, §5.4,
§6, §7.3-7.4, §8) перечислены с trade-offs, выбор — за пользователем.
