#!/usr/bin/env python3
"""Автопостинг для @trading_pride (01.11.2026).
Раз в день: читает публичные страницы ~20 трейдинг-каналов ТОЛЬКО ради тем и ажиотажа,
пишет 2 ОРИГИНАЛЬНЫХ поста (новости / умное / смешное / мотивация), присылает владельцу в личку
с кнопками «Опубликовать / Отклонить». Публикует в канал веб-хук /api/tgbot после нажатия кнопки.
Чужие тексты не копируются и не переписываются: источники нужны только как список тем и фактов.
Секреты (GitHub): ANTHROPIC_API_KEY, CP_BOT_TOKEN (или TG_BOT_TOKEN), CP_OWNER_ID (или TG_CHAT_ID).
CP_DRY=1 — ничего не отправлять, только показать черновики."""
import os, re, json, html, random, datetime as dt, urllib.request, urllib.error, base64

HERE = os.path.dirname(os.path.abspath(__file__))
CH = json.load(open(os.path.join(HERE, 'sources.json'), encoding='utf-8'))['channels']
TOKEN = os.environ.get('CP_BOT_TOKEN') or os.environ.get('TG_BOT_TOKEN', '')
OWNER = os.environ.get('CP_OWNER_ID') or os.environ.get('TG_CHAT_ID', '')
API_KEY = os.environ.get('ANTHROPIC_API_KEY', '')
MODEL = os.environ.get('CP_MODEL', 'claude-sonnet-5-5')
FALLBACK_MODELS = ['claude-sonnet-5-5', 'claude-haiku-5-5']   # 01.12.2026: код 404 = такой модели нет; пробуем следующую
DRY = os.environ.get('CP_DRY', '') == '1'
REPO = os.environ.get('GITHUB_REPOSITORY', 'turop0001/Trading-Pride')
GH = os.environ.get('GITHUB_TOKEN', '')
DRAFTS = 'channel/drafts.json'
BRANCH = 'channel'   # не 'state': state_sync.py пересобирает ту ветку одним force-push-коммитом и стирал очередь (09.11.2026)
CATS = {'news': 'ХАЙПОВАЯ НОВОСТЬ про рынки/трейдинг', 'smart': 'УМНАЯ МЫСЛЬ про трейдинг (механика рынка, риск, дисциплина)',
        'humor': 'СМЕШНОЕ про трейдинг (своя шутка/ситуация, не копия мема)', 'motiv': 'МОТИВАЦИЯ для развития и польза (конкретный совет/привычка)',
        'diary': 'ДНЕВНИК ЧЕЛЛЕНДЖА: личный отчёт от первого лица по цифрам из блока ДАННЫЕ СЧЁТА (процент этапа, неделя, сколько сделок, просадка), честно, и минус и плюс, спокойно',
        'review': 'ИТОГ НЕДЕЛИ: что вышло по цифрам из блока ДАННЫЕ СЧЁТА, что сработало, что нет, что в плане на следующую неделю',
        'thought': 'МЫСЛЬ НА ХОДУ: 1–3 очень короткие строки строчными буквами, как пишут другу в личку (наблюдение с рынка или из дня), без пафоса и без вывода',
        'story': 'ИСТОРИЯ или РАЗБОР: короткий жизненный случай из трейдинга/рынка (типичная ошибка новичка, как сработал или не сработал приём, момент из истории рынка), в конце вопрос к читателям',
        'trade': 'РАЗБОР СДЕЛКИ: почему был вход (тезисы без цифр), по данным блока ДАННЫЕ СДЕЛКИ',
        'poll': 'ОПРОС',
        'club': 'КЛУБ TRADING PRIDE: большой пост про наш закрытый клуб по данным блока ФАКТЫ ПРО КЛУБ',
        'clubq': 'КЛУБ, КОРОТКО: вброс с вопросами про частые проблемы трейдеров и ответом, что у нас это решено, по блоку ФАКТЫ ПРО КЛУБ'}
MODE = os.environ.get('CP_MODE', '')   # urgent: проверка срочных новостей днём


def http(url, data=None, headers=None, method=None, timeout=40):
    h = {'User-Agent': 'Mozilla/5.0 (compatible; TradingPrideBot/1.0)'}; h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')


def views_num(s):
    s = (s or '').replace(',', '.').strip()
    try:
        if s.endswith('K'): return int(float(s[:-1]) * 1000)
        if s.endswith('M'): return int(float(s[:-1]) * 1000000)
        return int(float(s))
    except Exception:
        return 0


def fetch(u):
    """Посты публичной страницы канала (последние ~20): [(views, text, when)]. Отсечку по давности делает collect (у юмора и обучения она шире, они пишут реже)."""
    out = []
    try:
        page = http('https://t.me/s/' + u, headers={'User-Agent': 'Mozilla/5.0'}, timeout=20)
    except Exception as e:
        print('  ! ' + u + ': ' + str(e)[:80]); return out
    for blk in page.split('tgme_widget_message_wrap')[1:]:
        m = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>', blk, re.S)
        if not m: continue
        t = re.sub(r'<br\s*/?>', ' ', m.group(1)); t = re.sub(r'<[^>]+>', '', t); t = html.unescape(t)
        t = re.sub(r'https?://\S+|t\.me/\S+|@\w+', '', t); t = re.sub(r'\s+', ' ', t).strip()
        d = re.search(r'datetime="([^"]+)"', blk)
        try:
            when = dt.datetime.fromisoformat(d.group(1))
        except Exception:
            continue
        v = re.search(r'tgme_widget_message_views">([^<]+)<', blk)
        if len(t) > 40: out.append((views_num(v.group(1) if v else ''), t[:500], when))
    return out


POOL_OF = {'news': ['news', 'analysis'], 'humor': ['humor', 'smart'], 'smart': ['smart', 'edu', 'analysis'], 'motiv': ['edu', 'smart', 'analysis'], 'story': ['analysis', 'edu', 'smart'], 'trade': ['analysis']}
WIN_H = {'news': 36, 'analysis': 72, 'edu': 24 * 10, 'humor': 24 * 10, 'smart': 24 * 10}   # окно давности (часы) по рубрике канала


def collect():
    """Пулы сырья по рубрикам каналов: {'news': [(views, text, id)], 'humor': [...], ...}. Топ-5 свежих постов каждого канала; id = хеш текста, чтобы не брать одну идею дважды."""
    import hashlib
    now = dt.datetime.now(dt.timezone.utc); pools = {}
    for c in CH:
        got = [x for x in fetch(c['u']) if (now - x[2]).total_seconds() <= WIN_H.get(c['cat'], 36) * 3600]
        got = sorted(got, key=lambda x: x[0], reverse=True)[:5]
        print('  %-24s %-8s %d' % (c['u'], c['cat'], len(got)))
        for v, t, _ in got: pools.setdefault(c['cat'], []).append((v, t, hashlib.md5(t.encode()).hexdigest()[:10]))
    for k in pools: pools[k].sort(reverse=True)
    return pools


ONLY = os.environ.get('CP_ONLY', '')


def plan(today):
    """Утро (слот 10:00 МСК) = ВСЕГДА новость. Вечер (19:00) = по кругу смешное / умное / мотивация / история."""
    if ONLY in CATS: return [ONLY]
    if MODE == 'urgent': return ['news']
    week = ['diary', 'trade', 'clubq', 'club', 'review', 'humor', 'clubq']   # пн..вс: вечерний слот 19:00 МСК (план 13.12.2026); trade без плюсовой сделки заменяется на thought/motiv
    return ['news'] + (['poll'] if today.weekday() in POLL_DAYS else []) + [week[today.weekday()]]


def recent_topics():
    try: d, _ = load_drafts()
    except Exception: return ''
    xs = [v for v in sorted(d.values(), key=lambda v: v.get('ts', ''))[-10:] if v.get('status') != 'rejected' or not v.get('reason')]
    return '\n'.join('- ' + v['text'].split('\n')[0][:90] for v in xs[-8:])


def lessons():
    """Замечания владельца к отклонённым черновикам + удачные опубликованные: учим стиль."""
    try: d, _ = load_drafts()
    except Exception: return ''
    rej = [v for v in sorted(d.values(), key=lambda v: v.get('ts', ''))[-40:] if v.get('status') == 'rejected' and v.get('reason')][-8:]
    ok = [v for v in sorted(d.values(), key=lambda v: v.get('ts', ''))[-40:] if v.get('status') == 'published'][-2:]
    out = ''
    if rej: out += '\nЗАМЕЧАНИЯ ВЛАДЕЛЬЦА К ПРОШЛЫМ ЧЕРНОВИКАМ (обязательно учти, не повторяй ошибки):\n' + '\n'.join('- %s (было: «%s…»)' % (v['reason'], v['text'][:60].replace('\n', ' ')) for v in rej)
    if ok: out += '\nЭТИ ПОСТЫ ВЛАДЕЛЕЦ ОДОБРИЛ (ориентир по тону и длине, не копируй):\n' + '\n---\n'.join(v['text'] for v in ok)
    return out


def ask_llm(cats, rows, today, extra_add=''):
    extra = lessons() + extra_add
    wd = today.weekday()
    if 'news' in cats:
        extra += '\nНОВОСТЬ ДНЯ: ' + ('СРОЧНО. Пиши, только если есть действительно срочное мировое событие, о котором пишут минимум 3 источника или оно набрало взрывной охват и двигает форекс или индексы. Если такого нет, верни {"posts":[]}.' if MODE == 'urgent' else 'суббота: итоги недели на рынках и главное, что запомнилось.' if wd == 5 else 'воскресенье: что ждёт рынки на новой неделе (заседания ЦБ, ключевые данные, отчёты), только то, что есть в сырье, иначе общие ориентиры без выдуманных дат.' if wd == 6 else 'самая громкая мировая новость за ночь и утро.')
    seen = recent_topics()
    if seen: extra += '\nТЕМЫ, КОТОРЫЕ УЖЕ БЫЛИ В ПОСЛЕДНИЕ ДНИ (не повторяй, бери другое):\n' + seen
    src = '\n'.join('%d. %s' % (i + 1, t) for i, (v, t, _id) in enumerate(rows)) or '(источники сегодня пусты)'
    def q(i, c):   # живой вопрос к читателям: в историях всегда, в остальных примерно в каждом третьем посте
        return c == 'story' or (today.toordinal() + i) % 3 == 0
    want = '\n'.join('%d) %s%s' % (i + 1, CATS[c], ' [В КОНЦЕ ВОПРОС: ' + ('ответ смайлом-реакцией. Задай один конкретный вопрос из ситуации поста и сразу дай 2–3 варианта ответа смайлами, каждый со своим смыслом. Пример: «Было такое? 🔥 да, постоянно / 😅 пару раз / 😎 я по плану»' if True else 'ответ в комментариях (у канала есть группа обсуждения). Задай один конкретный вопрос из ситуации поста, на который легко ответить парой слов, и позови написать в комментариях естественно, без казёнщины. Пример: «а твой самый глупый слив какой был? расскажи в комментах»') + '. Не «а как вы думаете?»]' if q(i, c) else ' [без вопроса в конце]') for i, c in enumerate(cats))
    prompt = f"""Ты редактор телеграм-канала @trading_pride (трейдинг: форекс, индексы, акции; без крипты). Дата: {today}.
Ниже — свежие посты из популярных трейдинг-каналов. Для новости это факты дня. Для смешного и полезного это ИДЕИ: берёшь механику шутки или мысль и пишешь заново своими словами, со своим примером и деталями, не пересказывая предложение за предложением.
Напиши {len(cats)} ОРИГИНАЛЬНЫХ поста на русском:
{want}

ГЛАВНОЕ — ГОЛОС. Ты пишешь так, будто объясняешь другу-трейдеру в личке или за кофе. Просто, по-человечески, как говорят, а не как пишут. На «ты» или от «я/мы». Короткие рубленые фразы вперемешку с чуть более длинными. Можно сленг трейдеров (стоп, лонг, шорт, пробой, ложный пробой, депозит, слив) и лёгкую самоиронию. Есть мнение и эмоция: удивило, смешно, бесит, респект. Пиши как реально пишут сильные телеграм-каналы: цепляющая первая строка, дальше по делу, без вступлений.
ЖЁСТКИЕ ПРАВИЛА:
- ЧЕЛОВЕЧНОСТЬ: пост должен читаться так, будто его написал живой трейдер, а не нейросеть. Простые слова, разговорный ритм, лексика русскоязычных трейдинг-чатов (ATH, FVG, хаи и лои, PDH/PDL, фракталы, зоны ликвидности, снятие ликвидности, SMT, слом структуры, поддержка и сопротивление, лонги и шорты, «зажали позицию» = открыли), по делу и без перебора. Без списков с маркерами и нумерации.
- Пиши с нуля своими словами. Источники — только сырьё: что обсуждают сегодня. Не повторяй их формулировки, шутки и порядок мысли.
- Новость: только мировые события, которые двигают ФОРЕКС и ИНДЕКСЫ (ФРС и другие ЦБ, макростатистика США/ЕС/Британии/Японии/Китая, нефть, золото, доллар, отчёты мегакомпаний, геополитика с реальным рыночным эффектом). Без крипты и локальной российской повестки. Источники бывают на английском: пересказывай факты по-русски своими словами. Бери тему, которая встречается в нескольких источниках или набрала много просмотров.
- Новость: только факты из сырья. Никаких выдуманных цифр, дат, имён. Не уверен — выбери другую тему или напиши «пишут, что…». В конце одна строка простыми словами, что это значит для трейдера, без прогноза цены.
- Никаких призывов купить/продать, гарантий, «сигналов», обещаний дохода. Без ссылок и @упоминаний, без названий чужих каналов.
- Смешное: возьми идею из сырья (приём шутки: ожидание против реальности, диалог, самоирония, сравнение с бытом) и сделай свою версию со свежей ситуацией. ЗАПРЕЩЕНО писать про то, что стоп выбило и цена ушла дальше, что закрыл раньше времени, что рынок охотится за моим стопом: это уже было много раз. Добрый юмор, без оскорблений.
- ФОРМАТ: 250–600 символов. Первая строка — крючок до 70 символов с одним эмодзи в начале. Дальше 2–4 короткие строки. Эмодзи по смыслу в начале ключевых строк, всего 3–6, без перебора. Никакой разметки (звёздочки, markdown, HTML).
ЗАПРЕЩЕНО (так пишут нейросети, это сразу выдаёт текст):
- Конструкции «не X, а Y», «это не просто X, это Y», «дело не в X».
- Длинные и короткие тире (— и –). Вместо них точка, запятая, двоеточие или скобки.
- Перечисления ровно из трёх пунктов ради красоты.
- Однострочные «выводы» в конце типа «вот что важно», «и это меняет всё», «вывод простой».
- Канцелярит и пафос: «ключевой», «важно отметить», «в современном мире», «давайте разберёмся», «стоит обратить внимание», «играет важную роль», «на фоне», «в условиях».
- Обращение «друзья», «коллеги», «дорогие трейдеры», и дежурные вопросы вроде «а как вы думаете?», «что скажете?». Вопрос в конце бывает только там, где это указано у поста, он про конкретную ситуацию.
- Заголовок-крючок в стиле «Всё, что нужно знать о…».
Примеры тона (свои, не копируй дословно):
  Новость: «🏦 ФРС опять никуда не торопится\nСтавку оставили как есть, и доллар сначала дёрнулся вниз, а потом вернулся обратно. Powell сказал, что ждёт ещё данных по инфляции. Для нас это значит: на ближайших свечах будет шумно, но направление пока не выбрано.»
  Смешное: «😅 Поставил стоп. Цена подошла, выбила, развернулась и улетела без меня\nЗнакомо? Рынок как будто читает мой терминал. Утешаю себя тем, что хоть депозит остался при мне.»
- Для КАЖДОГО поста добавь "media": {{"type":"photo|video|gif|card","query":"2–4 слова НА АНГЛИЙСКОМ для поиска подходящего бесплатного фото/видео/гифки (например: stock market screen, trader stress, gold bars, oil rig, success sunrise)"}}. Новости и умное: photo или video. Смешное: gif. Мотивация: photo или video. Не уверен: card. Запрос к стоку делай КОНКРЕТНЫМ и непохожим на прошлые (список ниже), предмет или сцена, а не общие слова trading или chart.
- Для КАЖДОГО поста добавь "card": надпись для запасной картинки: "title" (2–6 слов, без эмодзи, суть) и "sub" (до 6 слов, можно пусто).
Верни ТОЛЬКО JSON: {{"posts":[{{"cat":"news|smart|humor|motiv|story","text":"...","media":{{"type":"..","query":".."}},"card":{{"title":"...","sub":"..."}}}}]}} — ровно {len(cats)} поста в том же порядке. Для смешного, умного, мотивации и истории добавь в пост поле "src": номер выбранной идеи из СЫРЬЯ (число).

{extra}

СЫРЬЁ:
{src}"""
    body = json.dumps({'model': MODEL, 'max_tokens': 3000, 'messages': [{'role': 'user', 'content': prompt}]}).encode()
    resp = None
    for mdl in [MODEL] + [m for m in FALLBACK_MODELS if m != MODEL]:
        try:
            resp = json.loads(http('https://api.anthropic.com/v1/messages', json.dumps({'model': mdl, 'max_tokens': 3000, 'messages': [{'role': 'user', 'content': prompt}]}).encode(), {'x-api-key': API_KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'}, 'POST', 120))
            if mdl != MODEL: print('Модель %s не найдена, написал через %s' % (MODEL, mdl))
            break
        except urllib.error.HTTPError as e:
            if e.code != 404: raise
            print('404 для модели', mdl)
    if resp is None: raise urllib.error.HTTPError('https://api.anthropic.com/v1/messages', 404, 'no model', {}, None)
    txt = ''.join(b.get('text', '') for b in resp.get('content', []))
    j = json.loads(txt[txt.find('{'):txt.rfind('}') + 1])
    return j.get('posts', [])


BAD = re.compile(r'https?://|t\.me|@\w|гарантир|100\s*%\s*прибыл|купи(те)?\b|продавай|[—–]|не\s+просто|важно отметить|ключев|давайте|друзья|коллеги|в современном|играет важную|обратить внимание|не\s+[^.!?\n]{1,40},\s*а\s|[Ээ]то\s+не\s+[^.!?\n]{1,50}[.!]\s*(Это|Это\s+—)|не\s+[^.!?\n]{1,50}[.!]\s*[А-ЯЁ][а-яё]+\s+(это|просто|единственн)', re.I)


def valid(p):
    if p.get('cat') == 'poll':
        pl = p.get('poll') or {}; o = pl.get('opts') or []; q = pl.get('q', '')
        return 8 <= len(q) <= 150 and 2 <= len(o) <= 4 and all(1 <= len(x) <= 40 for x in o) and not BAD.search(q + ' ' + ' '.join(o))
    t = p.get('text', '')
    _c = p.get('cat'); lo, hi, em = (30, 300, 0) if _c == 'thought' else ((100, 450, 1) if _c == 'clubq' else ((250, 900, 2) if _c == 'club' else (200, 800, 2)))
    return p.get('cat') in CATS and lo <= len(t) <= hi and not BAD.search(t) and sum(1 for ch in t if ord(ch) > 0x2000) >= em and 2 <= len((p.get('card') or {}).get('title', '')) <= 60


FMT = {
    'club': ['вопрос про боль, потом что внутри клуба короткими строками и приглашение', 'день трейдера без клуба и с клубом, коротко и без цифр', 'частые срывы (тильт, FOMO, усталость, азарт) и как система их убирает из решений', 'что внутри клуба: кабинет, сигналы под счёт, журнал, созвоны, статистика, поддержка', 'для кого клуб: челлендж, funded, личный депозит, несколько счетов в одном кабинете'],
    'clubq': ['2–3 коротких вопроса про эмоции в сделках и ответ: у нас это решено системой', 'вопрос про закрытие сделок на эмоциях и ответ про персональные сигналы', 'вопрос про усталость и невнимательность и ответ про систему и автоматизацию', 'вопрос про журнал, который некогда вести, и ответ про автоматический журнал со скринами', 'вопрос про несколько счетов и компаний и ответ про один кабинет', 'вопрос про сомнения в статистике и ответ про открытую честную статистику реальных сделок', 'вопрос про одиночество в трейдинге и ответ про комьюнити, созвоны и поддержку'],
    'trade': ['тезисами: 3–4 причины входа и чем закончилось', 'сделка по шагам: ждали, увидели, зажали позицию, вышли', 'коротко, 2–3 строки: одна главная причина входа и результат', 'один главный сигнал, на который смотрели, и что почти заставило пропустить сделку', 'логика входа и вопрос читателям в конце: как бы вы это прочитали', 'сравнение с похожей сделкой, где такого сигнала не было (без цифр)'],
    'news': ['главная новость, реакция рынка, что смотреть дальше', 'цифры против прогноза: что вышло и что ждали', 'кто выиграл и кто проиграл на этой новости', 'что случилось, почему, какие инструменты заденет', 'коротко и сухо: факт, цифра, одна мысль', 'контекст: что было раньше и чем это отличается от прошлых раз'],
    'humor': ['ожидание и реальность', 'диалог трейдера с самим собой', 'виды трейдеров по поведению', 'совет наоборот (сарказм)', 'сравнение трейдинга с бытовой ситуацией (кухня, пробки, спортзал)', 'мини-история из трёх строк с неожиданной концовкой', 'если бы рынок был человеком', 'мысли в понедельник утром, в пятницу вечером', 'подборка из 4 коротких шуток-наблюдений'],
    'smart': ['термин простыми словами с примером', 'частая ошибка и как её исправить', 'одна цифра или факт и что из него следует', 'правило из практики с коротким примером', 'мини-чек-лист из 4–5 пунктов', 'вопрос новичка и ответ на него', 'как читать одну конкретную вещь на графике или в календаре'],
    'motiv': ['история известного трейдера или инвестора (только проверяемые факты, без выдуманных цитат)', 'привычка недели, которую легко начать', 'как вести журнал сделок и что в нём смотреть', 'про терпение и дисциплину на примере из обычной жизни', 'как пережить серию неудач, не ломая план', 'итоги недели: что стоит проверить в своей торговле'],
    'story': ['случай из истории рынка (только известные факты)', 'типичная ошибка новичка и чем она закончилась', 'как работает один рыночный механизм на живом примере'],
}
NEWS_AREAS = ['ЦБ и ставки', 'макроданные (инфляция, занятость, ВВП, продажи)', 'отчёты и новости мегакомпаний', 'нефть и энергетика', 'золото и металлы', 'доллар, евро, фунт, иена', 'геополитика с реальным эффектом на рынки', 'итоги дня на рынке акций США или Европы', 'Азия и Китай', 'что выходит на этой неделе (календарь)']
STOP_RE = re.compile(r'стоп|выбил|выбива', re.I)
OLD_STORY_BAD = re.compile(r'выбил[аио]?\b|выбива|охот\w+ за (моим )?стоп|закрыл\w* раньше|раньше времени|снял\w* мой стоп', re.I)


def _words(t):
    return set(w for w in re.findall(r'[а-яёa-z0-9]{5,}', t.lower()))


def similar(t, recent, th=0.28):
    a = _words(t)
    for r in recent:
        b = _words(r)
        if a and b and len(a & b) / len(a | b) >= th: return True
    return False


def valid_ctx(p, recent_all, recent_nonnews):
    """valid + не похоже на последние посты + запрет на заезженные сюжеты (стоп выбило, закрыл раньше) в смешном и полезном."""
    if not valid(p): return False
    t = p.get('text', '')
    if similar(t, recent_all): print('  ~ похоже на недавний пост, пропуск'); return False
    if p.get('cat') not in ('news',) + OWN + EXTRA:
        if OLD_STORY_BAD.search(t): print('  ~ заезженный сюжет про стоп, пропуск'); return False
        if sum(1 for x in recent_nonnews[-8:] if STOP_RE.search(x)) >= 2 and STOP_RE.search(t): print('  ~ про стоп уже было, пропуск'); return False
    return True


def variety_extra(cat, drafts, pools, used_src):
    """Подсказки на разнообразие: формат подачи, область темы, запрещённые эмодзи-начала, прошлые запросы к стоку."""
    ds = sorted(drafts.values(), key=lambda v: v.get('ts', ''))
    same = [v for v in ds if v.get('cat') == cat][-8:]
    recent_fmt = set(v.get('fmt') for v in same[-5:])
    fm = [f for f in FMT.get(cat, []) if f not in recent_fmt] or FMT.get(cat, [])
    fmt = random.choice(fm) if fm else ''
    out = ''
    if fmt: out += '\nФОРМАТ ЭТОГО ПОСТА (держись его): ' + fmt + '.'
    firsts = [v['text'].split('\n')[0][:2].strip() for v in same[-5:] if v.get('text')]
    if firsts: out += '\nПЕРВЫЙ ЭМОДЗИ НЕ БРАТЬ ИЗ: ' + ' '.join(firsts) + ' (выбери другой по смыслу).'
    if cat == 'news':
        seen = ' | '.join(v['text'].split('\n')[0][:60] for v in same[-6:])
        out += '\nОБЛАСТЬ ТЕМЫ выбери ТУ, которой не было в последних новостях (' + seen + '). Варианты: ' + '; '.join(NEWS_AREAS) + '. Не пиши снова про Nvidia, нефть и Иран, если они были в последних трёх новостях. Концовку вида «Для нас это значит» используй не в каждой новости: допустимы «что смотреть дальше», «кого заденет», короткая ирония, просто факт без вывода.'
    else:
        out += '\nНЕ ПОВТОРЯЙ тему и сюжет последних постов этой рубрики: ' + ' | '.join(v['text'].split('\n')[0][:60] for v in same[-6:]) + '. ЗАПРЕЩЕНО про то, что стоп выбило / закрыл раньше времени / рынок охотится за стопом.'
    qs = [v.get('mq') for v in ds[-14:] if v.get('mq')]
    if qs: out += '\nЗАПРОСЫ К СТОКУ, КОТОРЫЕ УЖЕ БЫЛИ (не повторяй, придумай другой предмет или сцену): ' + '; '.join(qs) + '.'
    return out, fmt


FAILED = []   # (рубрика, причина) для сообщения владельцу

OWN = ('diary', 'review', 'thought', 'club', 'clubq')   # рубрики 13.12.2026: картинка всегда своя карточка Trading Pride с логотипом


def _raw(path, ref):
    h = {'Authorization': 'Bearer ' + GH, 'Accept': 'application/vnd.github.raw'}
    return json.loads(http('https://api.github.com/repos/%s/contents/%s?ref=%s' % (REPO, path, ref), None, h))


def cabinet_facts():
    """Цифры челленджа из кабинета (ветка feed): только проценты, без денег, лотов и номеров счетов. Пусто, если данных нет."""
    try:
        from zoneinfo import ZoneInfo
        st = _raw('feed/cabinet.json', 'feed').get('state') or {}; ea = _raw('feed/cabinet_ea.json', 'feed').get('byLogin') or {}
    except Exception as e:
        print('! кабинет недоступен:', str(e)[:100]); return ''
    tz = ZoneInfo('Europe/Riga'); now = dt.datetime.now(tz)
    dk = lambda ms: dt.datetime.fromtimestamp(ms / 1000, tz).date()
    wk0 = now.date() - dt.timedelta(days=now.weekday())
    cos = {c.get('id'): c for c in st.get('companies', [])}
    out = []
    for a in st.get('accounts', []):
        if a.get('kind') in ('personal', 'funded') or a.get('status') in ('planned', 'closed', 'failed') or not a.get('login'): continue
        e = ea.get(str(a['login']))
        if not e: continue
        sb = float(a.get('startBal') or a.get('size') or 0)
        if not sb: continue
        c = cos.get(a.get('co')) or {}; ps = a.get('phaseStart') or a.get('start') or 0
        tr = [t for t in e.get('trades', []) if t['tc'] * 1000 >= ps and not (a.get('phaseStart0') and t['tc'] * 1000 < a['phaseStart0'])]
        net = lambda t: t['profit'] + (t.get('comm') or 0) + (t.get('swap') or 0)
        wins = sum(1 for t in tr if net(t) > 0.005); loss = sum(1 for t in tr if net(t) < -0.005)
        wk = sum(net(t) for t in tr if dk(t['tc'] * 1000) >= wk0); td = sum(net(t) for t in tr if dk(t['tc'] * 1000) == now.date())
        bal, eq = float(e['bal']), float(e['eq']); phase = 2 if a.get('phase') == 2 else 1
        tgt = c.get('p2' if phase == 2 else 'p1', 10); mx = c.get('max', 10)
        used = max(0.0, min(1.0, (sb - min(eq, sb)) / (sb * mx / 100)))
        out.append('Челлендж %s, этап %d: %+.2f%% к старту (цель +%s%%), за неделю %+.2f%%, сегодня %+.2f%%, сделок на этапе %d (в плюс %d, в минус %d), использовано общей просадки %d%% лимита.' % (c.get('name', 'проп'), phase, (bal - sb) / sb * 100, tgt, wk / sb * 100, td / sb * 100, len(tr), wins, loss, round(used * 100)))
    return '\n'.join(out)


EXTRA = ('trade', 'poll')
CLUB_SITE = 'https://trading-pride-three.vercel.app/tp-club.html'   # лендинг клуба; заменить, когда будет свой домен
CLUB_FACTS = '''
ФАКТЫ ПРО КЛУБ (используй ТОЛЬКО их, ничего не выдумывай; цены, суммы, проценты доходности, обещания и гарантии результата ЗАПРЕЩЕНЫ; слово «сигналы» ЗДЕСЬ можно, это исключение из правила выше):
- закрытый клуб TP | Trading Pride; у каждого участника личный кабинет
- персональные сигналы под твой счёт и направление: челлендж проп-компании, Funded или личный депозит; риск настроен заранее
- система не похожа на большинство: несколько видов торговых инструментов и форматов определения входа, больше 5 систем на разных активах. Без конкретики: не раскрывай правила, параметры, названия типов
- торговый журнал ведётся автоматически: все сделки, фильтры, скрины и описание, вручную ничего оформлять не надо
- несколько счетов и компаний подключаются в одном кабинете, удобно масштабироваться
- еженедельные созвоны и открытая честная статистика реальных сделок
- копитрейдинг: отдельная услуга для тех, у кого личный депозит и кто не хочет разбираться сам; сделки наших счетов копируются, статистика открытая, доходность разная и зависит от размера депозита. Про цифры доходности не пиши, обещаний нет
- персональное сопровождение 1 на 1 (менторство), отдельная услуга для тех, кому нужна личная работа: идём вместе от старта до Funded аккаунта и первого вывода, поддержка на всех этапах, регулярные созвоны, домашние задания, несколько месяцев работы. Не обещай результат и срок, пиши «идём вместе к Funded и первому выводу». Цену не называй
- пакеты (цены и слова «пакет №» не называй, можно «полный доступ» и «базовый»): ПОЛНЫЙ: Telegram-бот с персональными сигналами под твой счёт (на сколько лотов открывать позицию, вход и все уведомления по каждому счёту отдельно), личный кабинет в Telegram и на сайте, торговый журнал и полная аналитика, любое число счетов (личный деп, проп, Challenge, Funded), всё подтягивается с MT5 автоматически. БАЗОВЫЙ: закрытая группа с общими сигналами и процентом риска, те же входы по разным инструментам и направлениям, без персональных лотов, кабинета, журнала и автоподключения MT5. Отдельные услуги: копитрейдинг для личного депозита, персональное сопровождение 1 на 1, комьюнити для общения
- ежедневная поддержка в чате комьюнити
- главная идея: убираем эмоции из решений (тильт, FOMO, азарт, смена настроения, усталость и невнимательность) за счёт системности, персональных сигналов и автоматизации. Нельзя писать, что результат гарантирован или что эмоции исчезнут навсегда: пиши «убираем из решений», «результат меньше зависит от настроения»
- формат и цену не упоминай. Ссылок и @ не ставь. Призыв в конце: подробности на сайте клуба (ссылку припишет система, сам её не пиши) и вопросы можно написать нам в личку (контакт в описании канала, ник не пиши)
'''   # 13.12.2026: разбор сделки со своим скрином и опрос/вопрос к читателям
POLL_DAYS = (0, 2, 4, 6)    # пн, ср, пт, вс: опрос в дневном слоте 14:00 МСК


def slot_tag(c):
    return ' · утро 10:00' if c == 'news' else (' · день 14:00' if c == 'poll' else ' · вечер 19:00')


HUMAN = ('ТОН: пиши как живой трейдер, который сам сидел в этой сделке и пересказывает другу в личке или в трейдерском чате. На «ты» или ко всем, коротко, разговорно, можно «смотри», «короче», «ну и», лёгкая самоирония. '
         'Говори словарём, который реально используют в русскоязычных трейдинг-чатах: ATH, FVG, хаи и лои, PDH и PDL (хай и лой прошлого дня), фракталы, зоны ликвидности, снятие ликвидности, SMT, слом структуры, поддержка и сопротивление (S&R), ретест, инверсия FVG, лонги и шорты, тренд, сессии (Азия, Лондон, Нью-Йорк). '
         'Про вход говори как в чатах: «зажали позицию», «зашли в лонг», «взяли шорт», «сидим в позе». Термины ставь по делу, без перебора: 2–4 на пост, и если термин редкий, в одну фразу объясни простыми словами. '
         'Никаких списков с маркерами или нумерацией, никаких заголовков и жирного, никаких слов-штампов нейросетей. Должно быть видно, что пишет человек, а не робот.')

SYS_HINT = {
    'A': 'вход после снятия ликвидности азиатского диапазона и возврата цены обратно; допустимые тезисы: снятие хая или лоя азиатской сессии (зона ликвидности), возврат в диапазон, снятие PDH или PDL, направление старшего таймфрейма, окно лондонской или нью-йоркской сессии',
    'C': 'вход от зоны после снятия ликвидности; допустимые тезисы: снятие фрактала или PDH/PDL, реакция цены от зоны или от S&R, слом структуры после снятия, SMT с коррелирующим индексом (только если уместно), тренд на старшем таймфрейме, окно сессии',
    'GOLD5': 'золото, вход от FVG после снятия ликвидности; допустимые тезисы: ретест FVG, инверсия FVG, снятие фрактала или PDH/PDL перед входом, слом структуры, тренд на H1 в сторону сделки, окно сессии',
    'GOLD': 'золото, вход от FVG; допустимые тезисы: ретест FVG, инверсия FVG, снятие фрактала, тренд на H1, окно сессии',
    'ORB': 'пробой диапазона открытия сессии; допустимые тезисы: диапазон первых минут сессии, пробой и удержание, направление дня, окно сессии',
    'RNG': 'торговля от границ диапазона; допустимые тезисы: граница диапазона, реакция цены, снятие ликвидности',
}
SYM_RU = {'XAUUSD': 'золото', 'NAS100': 'Nasdaq 100', 'US100': 'Nasdaq 100', 'US500': 'S&P 500', 'US30': 'Dow Jones', 'GER40': 'DAX', 'UK100': 'FTSE 100', 'EURUSD': 'евро к доллару', 'GBPUSD': 'фунт к доллару', 'USDJPY': 'доллар к иене', 'XAGUSD': 'серебро'}


def _sess(ts):
    h = dt.datetime.fromtimestamp(ts, dt.timezone.utc).hour
    return 'азиатская' if (h < 7 or h >= 21) else ('лондонская' if h < 13 else 'нью-йоркская')


def trade_pick(drafts):
    """Плюсовая сделка последних ~40 часов (челлендж и фанд, не личные) с готовыми данными для скрина из ветки trade-shots. None, если нет."""
    import time as _t
    try:
        st = _raw('feed/cabinet.json', 'feed').get('state') or {}; ea = _raw('feed/cabinet_ea.json', 'feed').get('byLogin') or {}
        idx = _raw('trade_shots/index.json', 'trade-shots')
    except Exception as e:
        print('! сделки недоступны:', str(e)[:100]); return None
    used = set(v.get('tkey') for v in drafts.values() if v.get('tkey'))
    ok = set(str(a['login']) for a in st.get('accounts', []) if a.get('login') and a.get('kind') != 'personal' and a.get('status') not in ('planned', 'closed', 'failed'))
    now = _t.time(); best = None
    for login, e in ea.items():
        if login not in ok: continue
        for t in e.get('trades', []):
            key = '%s_%s' % (login, t.get('pos'))
            net = t['profit'] + (t.get('comm') or 0) + (t.get('swap') or 0)
            if net <= 0.005 or key in used or not t.get('tc') or now - t['tc'] > 40 * 3600 or not t.get('sl'): continue
            if not (idx.get(key) or {}).get('json'): continue
            risk = abs(t['open'] - t['sl'])
            if not risk: continue
            r = ((t['close'] - t['open']) if t['side'] == 'buy' else (t['open'] - t['close'])) / risk
            if r < 0.3: continue
            if not best or random.random() < 0.5: best = {'key': key, 'r': r, 't': t, 'json': idx[key]['json']}
    if not best: return None
    try: best['J'] = _raw(best['json'], 'trade-shots')
    except Exception as e:
        print('! нет данных для скрина:', str(e)[:100]); return None
    return best


def trade_prompt(pk):
    t, J = pk['t'], pk['J']
    sysn = J.get('sys') or ''; hint = next((v for k, v in SYS_HINT.items() if sysn.startswith(k)), 'тезисы только общие: направление, окно сессии')
    sym = SYM_RU.get(J.get('sym'), J.get('sym'))
    return ('\nЭТО ПОСТ «РАЗБОР СДЕЛКИ». ДАННЫЕ СДЕЛКИ (больше ничего не выдумывай):\n'
            '- инструмент: %s\n- направление: %s\n- сессия входа: %s\n- результат: в плюс, примерно %.1fR (можно назвать один раз, округлённо)\n- логика системы, из неё и только из неё бери тезисы: %s\n'
            'ФОРМАТ: длина и подача заданы выше строкой «ФОРМАТ ЭТОГО ПОСТА», держись её (длину 2–7 коротких строк связным текстом, ПЕРЕБИВАЕТ требования к длине выше). Первая строка: крючок с одним эмодзи. Логика входа только из допустимых тезисов, без цифр, не перечисляй все подряд, выбери нужные. Не начинай каждый раз одинаково. '
            'ЗАПРЕЩЕНО: цены и уровни, лоты, деньги в долларах, номера счетов, точное время, параметры и настройки системы, названия фильтров, слова «наша система использует». Это разбор «на что смотрели», а не инструкция как повторить. Без призыва входить. '
            'В card.title дай «%s · %s», card.sub можно пусто. ' % (sym, 'лонг' if t['side'] == 'buy' else 'шорт', _sess(t['to']), pk['r'], hint, sym, 'лонг' if t['side'] == 'buy' else 'шорт')) + HUMAN


def render_trade_png(pk_or_J, frame, path):
    """Чистый скрин сделки в стиле Trading Pride: свечи, вход, стоп и цель зонами, выход. Без ценовой оси, лотов, долларов и номеров счёта; результат только в R."""
    J = pk_or_J['J'] if 'J' in pk_or_J else pk_or_J
    try: import matplotlib
    except ImportError:
        import subprocess, sys; subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'matplotlib'], check=True); import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle
    from PIL import Image
    c = J.get(frame) or J.get('m5') or J.get('h1'); frame = frame if J.get(frame) else ('m5' if J.get('m5') else 'h1')
    long_ = J['side'] == 'buy'; op, cl, sl, tp = J['open'], J['close'], J['sl'], J.get('tp') or J['close']
    ie = max(i for i, k in enumerate(c) if k[0] <= J['to']) if any(k[0] <= J['to'] for k in c) else 0
    ix = max(i for i, k in enumerate(c) if k[0] <= J['tc']) if any(k[0] <= J['tc'] for k in c) else len(c) - 1
    risk = abs(op - sl) or 1e-9; rr = ((cl - op) if long_ else (op - cl)) / risk
    BG, FG = '#0a1c3c', '#e8eefc'
    fig, ax = plt.subplots(figsize=(10.8, 8.1), dpi=100); fig.patch.set_facecolor(BG); ax.set_facecolor(BG)
    ax.add_patch(Rectangle((ie, min(op, sl)), max(ix - ie, 1), abs(op - sl), color='#ff5d6c', alpha=0.16, lw=0))
    ax.add_patch(Rectangle((ie, min(op, tp)), max(ix - ie, 1), abs(tp - op), color='#3ddc97', alpha=0.16, lw=0))
    for i, (t, o, h, l, k) in enumerate(c):
        col = '#3ddc97' if k >= o else '#ff5d6c'
        ax.plot([i, i], [l, h], color=col, lw=1.1, zorder=3); ax.add_patch(Rectangle((i - 0.32, min(o, k)), 0.64, max(abs(k - o), risk * 0.01), color=col, zorder=4))
    ax.scatter([ie], [op], marker='^' if long_ else 'v', s=230, color='#ffd166', zorder=6, edgecolor='white')
    ax.scatter([ix], [cl], marker='X', s=200, color='white', zorder=7, edgecolor='#111')
    ax.annotate('вход', (ie, op), xytext=(0, -26 if long_ else 22), textcoords='offset points', ha='center', color='#ffd166', fontsize=15, fontweight='bold')
    ax.annotate('%+.1fR' % rr, (ix, cl), xytext=(0, 22), textcoords='offset points', ha='center', color='white', fontsize=17, fontweight='bold')
    lo = min(k[3] for k in c); hi = max(k[2] for k in c); pad = (hi - lo) * 0.08; ax.set_ylim(lo - pad, hi + pad * 2.5); ax.set_xlim(-1, len(c) + 1)
    off = J.get('off', 2); n = 6; xs = [int(i * (len(c) - 1) / (n - 1)) for i in range(n)]
    ax.set_xticks(xs); ax.set_xticklabels([dt.datetime.fromtimestamp(c[i][0] + off * 3600, dt.timezone.utc).strftime('%H:%M' if frame == 'm5' else '%d.%m') for i in xs], color='#9fb0d8', fontsize=12)
    ax.set_yticks([]); [s.set_visible(False) for s in ax.spines.values()]; ax.tick_params(length=0)
    sym = SYM_RU.get(J.get('sym'), J.get('sym')); ttl = '%s · %s' % (sym[:1].upper() + sym[1:], 'лонг' if long_ else 'шорт')
    fig.text(0.04, 0.945, ttl, color=FG, fontsize=26, fontweight='bold', va='center')
    fig.text(0.04, 0.9, '%s · время UTC+%d' % ('M5' if frame == 'm5' else 'H1', off), color='#9fb0d8', fontsize=13, va='center')
    fig.subplots_adjust(left=0.03, right=0.97, top=0.86, bottom=0.1)
    fig.savefig(path, facecolor=BG); plt.close(fig)
    img = add_logo(Image.open(path).convert('RGB')); img.save(path, 'PNG')


def llm_text(prompt, max_tokens=900):
    resp = None
    for mdl in [MODEL] + [m for m in FALLBACK_MODELS if m != MODEL]:
        try:
            resp = json.loads(http('https://api.anthropic.com/v1/messages', json.dumps({'model': mdl, 'max_tokens': max_tokens, 'messages': [{'role': 'user', 'content': prompt}]}).encode(), {'x-api-key': API_KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json'}, 'POST', 120)); break
        except urllib.error.HTTPError as e:
            if e.code != 404: raise
    if resp is None: raise RuntimeError('нет модели')
    return ''.join(b.get('text', '') for b in resp.get('content', []))


POLL_ANGLES = ['рынок сегодня или на этой неделе: куда пойдёт доллар, золото или индексы, где вы сидите перед важной новостью', 'привычки трейдера: сколько сделок в день, любимая сессия, на какой риск на сделку вы согласны',
               'сетапы: что вы чаще ловите (ретест FVG, снятие ликвидности, пробой уровня, откат по тренду)', 'психология: что делаешь после серии минусов, как переживаешь сделку против себя',
               'мини-викторина про термин трейдинга с одним правильным ответом среди вариантов', 'как торгуешь: по одному инструменту или по нескольким, со стопом в плюс или без, фиксируешь частями или целиком']


def gen_poll(today, drafts, pools):
    old = [v['text'][:90] for v in sorted(drafts.values(), key=lambda v: v.get('ts', '')) if v.get('cat') == 'poll'][-8:]
    ang = random.choice(POLL_ANGLES); heads = ' | '.join(x[1][:90] for x in pools.get('news', [])[:6])
    p = ('Ты ведёшь телеграм-канал @trading_pride (трейдинг: форекс, индексы, золото). Придумай ОДИН короткий вопрос-опрос для подписчиков на русском. Дата %s.\nУГОЛ: %s.\n'
         'Свежие заголовки рынка для идеи (если угол про рынок): %s\n'
         'Правила: вопрос до 110 символов, звучит как спросил бы человек в чате, на «ты» или ко всем, максимум один эмодзи в начале. Вариантов от 2 до 4, каждый до 28 символов, короткие, по-разному по смыслу, можно по одному эмодзи, без варианта «другое». '
         'Без призывов и советов, без точных цен. Не повторяй уже бывшие: %s\n%s\n'
         'Верни ТОЛЬКО JSON: {"q":"вопрос","opts":["вариант 1","вариант 2","вариант 3"]}') % (today, ang, heads or '(нет)', ' | '.join(old) or '(нет)', HUMAN)
    txt = llm_text(p, 500); j = json.loads(txt[txt.find('{'):txt.rfind('}') + 1])
    return {'q': str(j.get('q', '')).strip(), 'opts': [str(x).strip() for x in j.get('opts', [])]}


def gen_posts(cats, pools, today):
    """По одному запросу к модели на пост (до 4 попыток каждый): сырьё своей рубрики, формат, проверка на похожесть. Недостающее потом дозаказывает будильник канала."""
    try: drafts, _ = load_drafts()
    except Exception: drafts = {}
    ds = sorted(drafts.values(), key=lambda v: v.get('ts', ''))
    recent_all = [v['text'] for v in ds[-16:]]; recent_nn = [v['text'] for v in ds if v.get('cat') != 'news'][-10:]
    used_src = set(v.get('src_id') for v in drafts.values() if v.get('src_id'))
    out = []
    for c in cats:
        if c == 'poll':
            pl = None
            for att in range(4):
                try: pl = gen_poll(today, drafts, pools)
                except Exception as e: print('  опрос: сбой', repr(e)[:120]); pl = None
                if pl and valid({'cat': 'poll', 'poll': pl}) and not similar(pl['q'], recent_all): break
                pl = None
            if not pl: FAILED.append((c, 'опрос не получился')); continue
            out.append({'cat': 'poll', 'poll': pl, 'text': pl['q'] + ' | ' + ' / '.join(pl['opts'])}); recent_all.append(pl['q']); continue
        tpick = None
        if c == 'trade':
            tpick = trade_pick(drafts)
            if not tpick:
                c = 'thought' if today.weekday() == 1 else 'motiv'; print('  нет плюсовой сделки со скрином, беру рубрику', c)
        cand = [x for k in POOL_OF.get(c, ['news']) for x in pools.get(k, []) if x[2] not in used_src]
        top = cand[:14]; random.shuffle(top); rows = top[:8] if c != 'news' else cand[:45]
        add, fmt = variety_extra(c, drafts, pools, used_src)
        if c == 'thought': add += '\nФОРМАТ ЭТОГО ПОСТА (ПЕРЕБИВАЕТ ВСЕ ТРЕБОВАНИЯ К ДЛИНЕ И КРЮЧКУ ВЫШЕ): 1–3 коротких строки, строчными буквами, до 160 символов, эмодзи можно 0–1, без вопроса и без вывода. Пример тона: «строил такие планы утром по us индексам, а день решил по-своему». В card.title дай 2–5 слов сути мысли.'
        if c in ('diary', 'review'):
            facts = cabinet_facts()
            if not facts: FAILED.append((c, 'нет данных кабинета')); continue
            add += '\nДАННЫЕ СЧЁТА (ЕДИНСТВЕННЫЕ цифры, которые можно использовать, ничего не выдумывай и не округляй в красивую сторону; деньги, лоты и номера счетов не называть, только проценты):\n' + facts + '\nФОРМАТ ЭТОГО ПОСТА: 4–6 коротких строк от первого лица, честно про плюс и минус, спокойный тон, без хвастовства и без обещаний. card.title = главная цифра поста (например «+3,2% за неделю»), card.sub = «этап 1 челленджа».'
        if c == 'trade': add += trade_prompt(tpick)
        if c in ('club', 'clubq'):
            add += CLUB_FACTS + ('\nФОРМАТ ЭТОГО ПОСТА (ПЕРЕБИВАЕТ ТРЕБОВАНИЯ К ДЛИНЕ ВЫШЕ): 450–800 символов. Первая строка крючок с эмодзи. Дальше короткие строки, на каждую своё эмодзи по смыслу. В конце приглашение.' if c == 'club' else '\nФОРМАТ ЭТОГО ПОСТА (ПЕРЕБИВАЕТ ТРЕБОВАНИЯ К ДЛИНЕ ВЫШЕ): 150–380 символов. 2–3 коротких вопроса про реальную боль трейдеров, потом одна фраза ответа, что у нас это решено. Без списков. Живо, как в личке.')
        got = None; soft = None; why = []
        for att in range(4):
            r = [p for p in ask_llm([c], rows, today, add)]
            if not r: why.append('модель вернула пустой ответ'); print('  попытка %d для %s: пустой ответ' % (att + 1, c)); continue
            cand0 = dict(r[0]); cand0['cat'] = c   # рубрику задаёт план, а не ответ модели (для story модель отвечала smart/motiv и пост терялся)
            if valid_ctx(cand0, recent_all, recent_nn): got = cand0; break
            if valid(cand0) and soft is None: soft = cand0
            why.append('жёсткая проверка' if not valid(cand0) else 'похож на прошлые или заезженный сюжет')
            print('  попытка %d для %s не прошла (%s)' % (att + 1, c, why[-1]))
        if not got and soft:
            got = soft; got['soft'] = True; print('  беру запасной вариант для %s: прошёл жёсткую проверку, но похож на прошлые посты' % c)
        if not got: FAILED.append((c, ', '.join(sorted(set(why))) or 'нет ответа'))
        if got:
            got['fmt'] = fmt
            if c == 'club': got['text'] = got['text'].rstrip() + '\n\n👉 ' + CLUB_SITE
            if c in OWN or c == 'trade': got['media'] = {'type': 'card', 'query': ''}
            if c == 'trade': got['tpick'] = tpick
            try:
                si = int(got.get('src', 0))
                if c != 'news' and 1 <= si <= len(rows): got['src_id'] = rows[si - 1][2]
            except Exception: pass
            out.append(got); recent_all.append(got['text'])
    return out


PALETTE = {'club': ((6, 6, 8), (200, 150, 50), 'ЗАКРЫТЫЙ КЛУБ'), 'clubq': ((14, 10, 4), (170, 120, 40), 'TRADING PRIDE CLUB'), 'trade': ((10, 40, 55), (20, 150, 120), 'РАЗБОР СДЕЛКИ'), 'poll': ((30, 20, 60), (120, 70, 200), 'ОПРОС'), 'news': ((10, 25, 60), (30, 90, 200), 'НОВОСТИ РЫНКА'), 'smart': ((20, 20, 40), (90, 50, 160), 'ТРЕЙДЕРУ НА ЗАМЕТКУ'),
           'humor': ((70, 30, 10), (230, 120, 30), 'ТРЕЙДЕРСКИЙ ЮМОР'),
           'diary': ((8, 30, 70), (20, 130, 190), 'ДНЕВНИК ЧЕЛЛЕНДЖА'), 'review': ((25, 20, 60), (70, 90, 200), 'ИТОГ НЕДЕЛИ'), 'thought': ((15, 15, 25), (60, 60, 90), 'МЫСЛЬ ДНЯ'), 'story': ((40, 20, 50), (150, 60, 120), 'ИСТОРИЯ'), 'motiv': ((6, 50, 45), (20, 160, 120), 'РОСТ И ДИСЦИПЛИНА')}


def add_logo(img, width_frac=0.16, margin_frac=0.035, opacity=0.92):
    """Логотип Trading Pride в правом нижнем углу карточки (report_assets/logo.png), с лёгкой тенью. Если файла нет, карточка остаётся без логотипа."""
    from PIL import Image, ImageFilter
    try:
        lg = Image.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'report_assets', 'logo.png')).convert('RGBA')
        lg = lg.crop(lg.split()[3].getbbox())
    except Exception:
        return img
    img = img.convert('RGBA'); W, H = img.size
    w = int(W * width_frac); h = int(lg.height * w / lg.width); lg = lg.resize((w, h), Image.LANCZOS)
    lg.putalpha(lg.split()[3].point(lambda v: int(v * opacity)))
    m = int(W * margin_frac); x = W - w - m; y = H - h - m
    sh = Image.new('RGBA', img.size, (0, 0, 0, 0)); blk = Image.new('RGBA', lg.size, (0, 0, 0, 255))
    blk.putalpha(lg.split()[3].point(lambda v: int(v * 0.55))); sh.paste(blk, (x + 2, y + 3)); sh = sh.filter(ImageFilter.GaussianBlur(5))
    img = Image.alpha_composite(img, sh); img.alpha_composite(lg, (x, y))
    return img.convert('RGB')


def make_card(cat, card, path, alt=0):
    """Оригинальная картинка 1080x1080: градиент по рубрике + крупный заголовок + свечной узор. Без чужих изображений."""
    from PIL import Image, ImageDraw, ImageFont
    import random
    a, b, tag = PALETTE.get(cat, PALETTE['news']); W = 1080
    if alt:   # «Другая картинка» для своих карточек: тот же текст, другая палитра и узор
        a, b, _t = list(PALETTE.values())[(list(PALETTE).index(cat) + alt) % len(PALETTE)] if cat in PALETTE else (a, b, tag); card = dict(card, title=card.get('title', '') + ('' if alt % 2 else ' '))
    img = Image.new('RGB', (W, W)); px = img.load()
    for y in range(W):
        for x in range(W):
            k = (x + y) / (2 * W); px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * k) for i in range(3))
    d = ImageDraw.Draw(img, 'RGBA'); rnd = random.Random(card.get('title', ''))
    price = 880; x0 = 60
    for i in range(16):   # декоративные свечи
        o = price; price += rnd.randint(-45, 38); price = max(740, min(980, price)); h = abs(price - o) + 20
        top = min(o, price) - 10; col = (255, 255, 255, 70) if price <= o else (255, 255, 255, 38)
        d.line([(x0 + 24, top - 30), (x0 + 24, top + h + 30)], fill=(255, 255, 255, 60), width=3)
        d.rectangle([x0, top, x0 + 48, top + h], fill=col); x0 += 63
    def font(sz, bold=True):
        for f in ('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf' % ('-Bold' if bold else ''), '/usr/share/fonts/dejavu/DejaVuSans%s.ttf' % ('-Bold' if bold else '')):
            if os.path.exists(f): return ImageFont.truetype(f, sz)
        return ImageFont.load_default()
    d.rounded_rectangle([60, 70, 60 + 22 * len(tag) + 50, 140], 35, fill=(255, 255, 255, 40))
    d.text((85, 83), tag, font=font(34), fill=(255, 255, 255, 235))
    title = card.get('title', '').strip(); sz = 120
    while sz > 56:
        f = font(sz); lines = []; cur = ''
        for w in title.split():
            t = (cur + ' ' + w).strip()
            if d.textlength(t, font=f) <= W - 130: cur = t
            else: lines.append(cur); cur = w
        lines.append(cur)
        if len(lines) <= 4 and all(d.textlength(l, font=f) <= W - 130 for l in lines): break
        sz -= 8
    y = 230
    for l in lines:
        d.text((64, y + 4), l, font=f, fill=(0, 0, 0, 90)); d.text((60, y), l, font=f, fill='white'); y += int(sz * 1.18)
    sub = (card.get('sub') or '').strip()
    if sub: d.text((60, y + 20), sub, font=font(46, False), fill=(255, 255, 255, 215))
    img = add_logo(img)
    img.save(path, 'PNG')


PIXABAY = os.environ.get('PIXABAY_KEY', ''); PEXELS = os.environ.get('PEXELS_KEY', ''); GIPHY = os.environ.get('GIPHY_KEY', '')


def find_media(m, cat, used=None, v=0):
    """Лицензионные площадки: Pexels (фото/видео, свободная лицензия) и Giphy API. Нет ключа/результата -> None (будет карточка)."""
    import urllib.parse
    used = used if used is not None else set()   # 20.11.2026: адреса уже использованных картинок/видео/GIF — не повторять; v — номер замены (другая страница выдачи)
    typ, q = (m or {}).get('type', 'card'), urllib.parse.quote((m or {}).get('query', '') or 'trading')
    pg = 1 + (v % 4)
    try:
        if typ == 'gif' and GIPHY:
            r = []
            for qq in (q, urllib.parse.quote(urllib.parse.unquote(q).split()[0]), 'trading', 'money'):
                r = json.loads(http('https://api.giphy.com/v1/gifs/search?api_key=%s&q=%s&limit=25&offset=%d&rating=pg-13&lang=en' % (GIPHY, qq, 25 * (v % 4))))['data']
                r = [g for g in r if (g['images'].get('downsized_large', {}).get('url') or g['images']['original']['url']) not in used]
                if r: break
            random.shuffle(r)
            for g in r:
                u = g['images'].get('downsized_large', {}).get('url') or g['images']['original']['url']
                if int(g['images'].get('downsized_large', {}).get('size', 0) or 0) < 15000000: return ('animation', u)
        if typ == 'video' and PIXABAY:
            hv = json.loads(http('https://pixabay.com/api/videos/?key=%s&q=%s&per_page=20&page=%d&safesearch=true' % (PIXABAY, q, pg)))['hits']
            random.shuffle(hv)
            for vv in hv:
                if vv.get('duration', 99) > 25: continue
                mm = vv['videos'].get('medium') or vv['videos'].get('small')
                if mm and mm.get('size', 0) < 18000000 and mm['url'] not in used: return ('video', mm['url'])
        if typ in ('photo', 'video') and PIXABAY:
            h = json.loads(http('https://pixabay.com/api/?key=%s&q=%s&image_type=photo&orientation=horizontal&safesearch=true&per_page=30&page=%d' % (PIXABAY, q, pg)))['hits']
            h = [x for x in h if x['largeImageURL'] not in used]
            if h: return ('photo', random.choice(h)['largeImageURL'])
        if typ == 'video' and PEXELS:
            r = json.loads(http('https://api.pexels.com/videos/search?query=%s&per_page=8&size=medium&orientation=landscape' % q, headers={'Authorization': PEXELS}))['videos']
            for vv in r:
                if vv.get('duration', 99) > 25: continue
                fs = [f for f in vv['video_files'] if f.get('file_type') == 'video/mp4' and 600 <= (f.get('width') or 0) <= 1300]
                if fs and sorted(fs, key=lambda f: f['width'])[-1]['link'] not in used: return ('video', sorted(fs, key=lambda f: f['width'])[-1]['link'])
        if typ in ('photo', 'video') and PEXELS:
            r = json.loads(http('https://api.pexels.com/v1/search?query=%s&per_page=30&page=%d&orientation=landscape' % (q, pg), headers={'Authorization': PEXELS}))['photos']
            r = [x for x in r if x['src']['large'] not in used]
            if r: return ('photo', random.choice(r)['src']['large'])
    except Exception as e:
        print('! медиа не найдено:', str(e)[:100])
    return None


def http_bytes(url, timeout=40):
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (compatible; TradingPrideBot/1.0)'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def logo_photo(url):
    """Скачивает стоковое фото, ставит логотип и возвращает путь к файлу; при любой ошибке None (тогда фото уходит как раньше, по ссылке)."""
    try:
        import io, hashlib
        from PIL import Image
        img = Image.open(io.BytesIO(http_bytes(url))).convert('RGB')
        if img.width > 1600: img = img.resize((1600, int(img.height * 1600 / img.width)))
        path = '/tmp/lp_%s.jpg' % hashlib.md5(url.encode()).hexdigest()[:10]
        add_logo(img, 0.15).save(path, 'JPEG', quality=90)
        return path
    except Exception as e:
        print('! логотип на фото не поставился, фото без логотипа:', str(e)[:100]); return None


def edit_photo_file(chat, mid, path, caption, kb):
    import uuid
    bd = uuid.uuid4().hex; parts = []
    def fld(n, v): parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (bd, n, v)).encode())
    fld('chat_id', chat); fld('message_id', mid); fld('reply_markup', json.dumps(kb))
    fld('media', json.dumps({'type': 'photo', 'media': 'attach://f', 'caption': caption[:1024], 'parse_mode': 'HTML'}))
    parts.append(('--%s\r\nContent-Disposition: form-data; name="f"; filename="p.jpg"\r\nContent-Type: image/jpeg\r\n\r\n' % bd).encode() + open(path, 'rb').read() + b'\r\n')
    parts.append(('--%s--\r\n' % bd).encode())
    return json.loads(http('https://api.telegram.org/bot%s/editMessageMedia' % TOKEN, b''.join(parts), {'Content-Type': 'multipart/form-data; boundary=' + bd}, 'POST', 60))


def send_url_media(chat, kind, url, caption, kb):
    if kind == 'photo':
        lp = logo_photo(url)
        if lp: return send_photo(chat, lp, caption, kb)['result']['photo'][-1]['file_id']
    f = {'photo': 'photo', 'video': 'video', 'animation': 'animation'}[kind]
    p = {'chat_id': chat, f: url, 'caption': caption[:1024], 'parse_mode': 'HTML', 'reply_markup': kb}
    if kind == 'video': p['supports_streaming'] = True
    r = tg('send' + kind.capitalize(), p)['result']
    return r['photo'][-1]['file_id'] if kind == 'photo' else r[kind]['file_id']


def html_text(t):
    t = html.escape(t, quote=False); l = t.split('\n', 1)
    return '<b>' + l[0] + '</b>' + ('\n' + l[1] if len(l) > 1 else '')


def send_photo(chat, path, caption, kb):
    import uuid
    bd = uuid.uuid4().hex; parts = []
    def fld(n, v): parts.append(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (bd, n, v)).encode())
    fld('chat_id', chat); fld('caption', caption[:1024]); fld('parse_mode', 'HTML'); fld('reply_markup', json.dumps(kb))
    parts.append(('--%s\r\nContent-Disposition: form-data; name="photo"; filename="c.png"\r\nContent-Type: image/png\r\n\r\n' % bd).encode() + open(path, 'rb').read() + b'\r\n')
    parts.append(('--%s--\r\n' % bd).encode())
    return json.loads(http('https://api.telegram.org/bot%s/sendPhoto' % TOKEN, b''.join(parts), {'Content-Type': 'multipart/form-data; boundary=' + bd}, 'POST', 60))


def gh(method, path, data=None):
    h = {'Authorization': 'Bearer ' + GH, 'Accept': 'application/vnd.github+json'}
    if data is not None: h['Content-Type'] = 'application/json'
    return json.loads(http('https://api.github.com/repos/%s/%s' % (REPO, path), json.dumps(data).encode() if data is not None else None, h, method))


def load_drafts():
    try:
        r = gh('GET', 'contents/%s?ref=%s' % (DRAFTS, BRANCH))
        return json.loads(base64.b64decode(r['content']).decode()), r['sha']
    except urllib.error.HTTPError:
        return {}, None


def save_drafts(d, sha):
    keep = dict(sorted(d.items())[-60:])
    body = {'message': 'channel: черновики', 'branch': BRANCH, 'content': base64.b64encode(json.dumps(keep, ensure_ascii=False, indent=1).encode()).decode()}
    if sha: body['sha'] = sha
    gh('PUT', 'contents/' + DRAFTS, body)


def tg(method, payload):
    return json.loads(http('https://api.telegram.org/bot%s/%s' % (TOKEN, method), json.dumps(payload).encode(), {'Content-Type': 'application/json'}, 'POST'))


def used_media(drafts):
    return set(x['murl'] for x in drafts.values() if x.get('murl'))


def llm_media(text):
    """Для старых черновиков без запроса к стоку: просим у модели 2–4 английских слова для поиска картинки."""
    if not API_KEY: return None
    try:
        body = json.dumps({'model': MODEL, 'max_tokens': 80, 'messages': [{'role': 'user', 'content': 'Пост для телеграм-канала про трейдинг:\n' + text[:700] + '\n\nДай запрос для поиска подходящей бесплатной картинки на стоке: 2–4 слова на английском, конкретные предметы или сцена, без слов trading/chart/forex в каждом запросе. Ответ только JSON: {"type":"photo","query":"..."}'}]}).encode()
        r = json.loads(http('https://api.anthropic.com/v1/messages', body, {'x-api-key': API_KEY, 'anthropic-version': '2023-06-01', 'Content-Type': 'application/json'}, 'POST', 60))
        m = re.search(r'\{.*\}', r['content'][0]['text'], re.S)
        return json.loads(m.group(0)) if m else None
    except Exception as e:
        print('! запрос к модели за поисковой фразой не вышел:', str(e)[:100]); return None


def swap_media():
    """20.11.2026: «🖼 Другая картинка» / «Картинка не подходит» меняет ТОЛЬКО медиа в черновике (текст и статус «ждёт решения» остаются)."""
    did, chat, mid = os.environ.get('CP_SWAP', ''), os.environ.get('CP_CHAT', ''), os.environ.get('CP_MID', '')
    drafts, sha = load_drafts(); d = drafts.get(did)
    if not d: print('Черновик не найден:', did); return
    n = int(d.get('nsw', 0)) + 1; d['nsw'] = n
    if d['cat'] == 'trade' and d.get('tkey'):   # другой таймфрейм того же скрина сделки
        fr = 'h1' if d.get('tframe', 'm5') == 'm5' else 'm5'
        kbt = {'inline_keyboard': [[{'text': '✅ Опубликовать' + slot_tag('trade'), 'callback_data': 'ap:' + did}], [{'text': '🖼 Другая картинка', 'callback_data': 'pc:' + did}, {'text': '❌ Отклонить', 'callback_data': 'rj:' + did}]]}
        J = _raw('trade_shots/%s.json' % d['tkey'], 'trade-shots'); png = '/tmp/trade_sw_%s.png' % did; render_trade_png(J, fr, png)
        r = edit_photo_file(chat, int(mid), png, html_text(d['text']), kbt)
        if r.get('ok'): d['photo'] = r['result']['photo'][-1]['file_id']; d['tframe'] = fr; d['status'] = 'pending'
        save_drafts(drafts, sha); print('Скрин сделки заменён:', did, fr); return
    if d['cat'] in OWN and d.get('ct'):   # своя карточка Trading Pride с логотипом: меняем палитру и узор
        kb0 = {'inline_keyboard': [[{'text': '✅ Опубликовать' + slot_tag(d['cat']), 'callback_data': 'ap:' + did}], [{'text': '🖼 Другая картинка', 'callback_data': 'pc:' + did}, {'text': '❌ Отклонить', 'callback_data': 'rj:' + did}]]}
        png = '/tmp/card_sw_%s.png' % did; make_card(d['cat'], d['ct'], png, n)
        r = edit_photo_file(chat, int(mid), png, html_text(d['text']), kb0)
        if r.get('ok'): d['photo'] = r['result']['photo'][-1]['file_id']; d['status'] = 'pending'
        save_drafts(drafts, sha); print('Карточка заменена:', did); return
    base = {'type': d.get('mt') or 'photo', 'query': d.get('mq') or ''}
    if not base['query']:
        g = llm_media(d['text']); base = g or {'type': 'photo', 'query': {'news': 'stock market', 'smart': 'business strategy', 'humor': 'funny office', 'motiv': 'sunrise mountain', 'story': 'city night'}.get(d['cat'], 'finance')}
        d['mq'], d['mt'] = base['query'], base.get('type', 'photo')
    used = used_media(drafts); words = base['query'].split()
    variants = [base['query'], ' '.join(words[:2]) or base['query'], (base['query'] + ' ' + ['business', 'city', 'money', 'screen'][n % 4]).strip(), {'news': 'stock market', 'smart': 'business', 'humor': 'funny', 'motiv': 'success', 'story': 'city'}.get(d['cat'], 'finance')]
    got = None
    for qv in variants:
        got = find_media({'type': base.get('type', 'photo'), 'query': qv}, d['cat'], used, n)
        if got: break
    if not got:
        for qv in variants:   # если нужного вида нет, пробуем обычное фото
            got = find_media({'type': 'photo', 'query': qv}, d['cat'], used, n)
            if got: break
    kb = {'inline_keyboard': [[{'text': '✅ Опубликовать' + slot_tag(d['cat']), 'callback_data': 'ap:' + did}], [{'text': '🖼 Другая картинка', 'callback_data': 'pc:' + did}, {'text': '❌ Отклонить', 'callback_data': 'rj:' + did}]]}
    if not got:
        tg('editMessageReplyMarkup', {'chat_id': chat, 'message_id': int(mid), 'reply_markup': kb})
        tg('sendMessage', {'chat_id': chat, 'text': 'Не нашёл новую картинку (сток ничего не вернул). Попробуй ещё раз позже.'}); save_drafts(drafts, sha); return
    kind, url = got
    med = {'type': {'photo': 'photo', 'video': 'video', 'animation': 'animation'}[kind], 'media': url, 'caption': html_text(d['text'])[:1024], 'parse_mode': 'HTML'}
    lp = logo_photo(url) if kind == 'photo' else None
    r = edit_photo_file(chat, int(mid), lp, html_text(d['text']), kb) if lp else tg('editMessageMedia', {'chat_id': chat, 'message_id': int(mid), 'media': med, 'reply_markup': kb})
    if r.get('ok'):
        res = r['result']; d['photo'] = res['photo'][-1]['file_id'] if res.get('photo') else (res.get('animation') or res.get('video') or {}).get('file_id', d.get('photo'))
    else:
        print('! editMessageMedia не вышло:', str(r)[:200])   # запасной путь: новое сообщение с новой картинкой, старое остаётся выше
        d['photo'] = send_url_media(chat, kind, url, html_text(d['text']), kb)
    d['kind'] = kind; d['murl'] = url; d['status'] = 'pending'
    save_drafts(drafts, sha); print('Картинка заменена:', did, kind, url[:80])


def main():
    if os.environ.get('CP_SWAP'):
        try: return swap_media()
        except Exception as e:   # не оставляем на кнопках «⏳ Ищу…»: возвращаем обычные кнопки и сообщаем
            print('! замена картинки упала:', repr(e)[:200])
            did, chat, mid = os.environ.get('CP_SWAP', ''), os.environ.get('CP_CHAT', ''), os.environ.get('CP_MID', '')
            try:
                tg('editMessageReplyMarkup', {'chat_id': chat, 'message_id': int(mid), 'reply_markup': {'inline_keyboard': [[{'text': '✅ Опубликовать', 'callback_data': 'ap:' + did}], [{'text': '🖼 Другая картинка', 'callback_data': 'pc:' + did}, {'text': '❌ Отклонить', 'callback_data': 'rj:' + did}]]}})
                tg('sendMessage', {'chat_id': chat, 'text': 'Не получилось заменить картинку (%s). Нажми «🖼 Другая картинка» ещё раз.' % repr(e)[:100]})
            except Exception: pass
            raise SystemExit(1)
    today = dt.datetime.now(dt.timezone.utc).date()
    if MODE != 'urgent' and os.environ.get('GITHUB_EVENT_NAME') == 'schedule':
        dd, _ = load_drafts()   # запоздавший запуск по расписанию (или после будильника /api/chtick): сегодняшние черновики уже есть — не дублировать
        if any(not v.get('urgent') and v.get('ts', '')[:10] == today.isoformat() for v in dd.values()): print('Черновики за сегодня уже есть'); return
    print('Читаю каналы:'); pools = collect()
    cats = plan(today); print('План:', cats, '· сырья по рубрикам:', {k: len(v) for k, v in pools.items()})
    posts = []; ask_ok = True
    CF = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'custom_post.json')
    CUSTOM = {}
    if os.path.exists(CF):   # свой готовый текст (написан вручную): без ИИ, в тот же редактор; один раз (по id)
        try: CUSTOM = json.load(open(CF, encoding='utf-8'))
        except Exception: CUSTOM = {}
    if CUSTOM and CUSTOM.get('id') in load_drafts()[0]: CUSTOM = {}
    if API_KEY and not CUSTOM:
        try:
            posts = gen_posts(cats, pools, today)
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', 'replace')[:300]
            print('Ошибка API Anthropic:', e.code, body)
            hint = 'Пополните баланс на console.anthropic.com → Billing.' if 'credit' in body.lower() or e.code in (400, 402) else ('Модель не найдена: проверьте CP_MODEL в настройках (ключ тут ни при чём).' if e.code == 404 else 'Проверьте ключ ANTHROPIC_API_KEY.')
            if TOKEN and OWNER and not DRY:
                try: tg('sendMessage', {'chat_id': OWNER, 'text': 'Автопостинг: не удалось написать черновики (код %s). %s' % (e.code, hint)})
                except Exception: pass
            return
        except Exception as e:
            print('Ошибка при написании постов:', repr(e)[:300])
            if TOKEN and OWNER and not DRY:
                try: tg('sendMessage', {'chat_id': OWNER, 'text': 'Автопостинг: сбой при написании постов (%s). Напишу в чат Claude, исправлю.' % repr(e)[:150]})
                except Exception: pass
            raise SystemExit(1)
    elif not CUSTOM:
        print('НЕТ ANTHROPIC_API_KEY — черновики не сгенерированы')
    if CUSTOM:
        posts = [{'cat': 'news', 'text': CUSTOM['text'], 'card': {'title': CUSTOM.get('title', 'Срочно'), 'sub': ''}, 'media': {'type': 'photo', 'query': CUSTOM.get('query', 'stock market crash red')}}]
    if MODE == 'urgent' and not posts: print('Срочного нет'); return
    if not posts:
        print('Нет годных черновиков — выходим')
        if TOKEN and OWNER and not DRY and MODE != 'urgent':
            try: tg('sendMessage', {'chat_id': OWNER, 'text': 'Автопостинг: черновик не получился (%s). Будильник попробует ещё раз; если не выйдет, напиши в чат Claude.' % '; '.join('%s: %s' % x for x in FAILED)[:200]})
            except Exception: pass
        return
    for p in posts: print('\n--- %s ---\n%s' % (p['cat'], p['text']))
    if DRY: print('\nCP_DRY=1: ничего не отправлено'); return
    if not (TOKEN and OWNER): print('НЕТ CP_BOT_TOKEN/CP_OWNER_ID'); return
    drafts, sha = load_drafts()
    if MODE == 'urgent' and not CUSTOM and any(v.get('urgent') and v.get('ts', '')[:10] == today.isoformat() for v in drafts.values()): print('Срочная за сегодня уже была'); return
    used = used_media(drafts)
    for i, p in enumerate(posts):
        did = '%s-%s' % (today.strftime('%Y%m%d'), (CUSTOM['id'].split('-')[-1] if CUSTOM else 'u%d' % (i + 1)) if MODE == 'urgent' else ('1' if p['cat'] == 'news' else '3' if p['cat'] == 'poll' else '2'))
        drafts[did] = {'cat': p['cat'], 'text': p['text'], 'status': 'pending', 'urgent': MODE == 'urgent', 'ts': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')}
        kb = {'inline_keyboard': [[{'text': '✅ Опубликовать' + slot_tag(p['cat']), 'callback_data': 'ap:' + did}], [{'text': '🖼 Другая картинка', 'callback_data': 'pc:' + did}, {'text': '❌ Отклонить', 'callback_data': 'rj:' + did}]]}
        if p['cat'] == 'poll':
            kbp = {'inline_keyboard': [[{'text': '✅ Опубликовать' + slot_tag('poll'), 'callback_data': 'ap:' + did}], [{'text': '❌ Отклонить', 'callback_data': 'rj:' + did}]]}
            try:
                r = tg('sendPoll', {'chat_id': OWNER, 'question': p['poll']['q'], 'options': p['poll']['opts'], 'is_anonymous': True, 'reply_markup': kbp})
                if not r.get('ok'): raise RuntimeError(str(r)[:150])
                drafts[did]['poll'] = p['poll']
            except Exception as e:
                print('! опрос не отправился:', str(e)[:150]); drafts.pop(did, None)
            continue
        try:
            drafts[did]['mq'] = (p.get('media') or {}).get('query', ''); drafts[did]['mt'] = (p.get('media') or {}).get('type', 'photo'); drafts[did]['ct'] = p.get('card'); drafts[did]['fmt'] = p.get('fmt', ''); drafts[did]['src_id'] = p.get('src_id', '')
            tdone = False
            if p['cat'] == 'trade' and p.get('tpick'):
                try:
                    png = '/tmp/trade_%s.png' % did; fr0 = random.choice(['m5', 'm5', 'h1']); render_trade_png(p['tpick'], fr0, png)
                    r = send_photo(OWNER, png, html_text(p['text']), kb)
                    drafts[did]['photo'] = r['result']['photo'][-1]['file_id']; drafts[did]['kind'] = 'photo'; drafts[did]['tkey'] = p['tpick']['key']; drafts[did]['tframe'] = fr0; tdone = True
                except Exception as e: print('! скрин сделки не вышел, делаю карточку:', repr(e)[:150])
            got = None if tdone else find_media(p.get('media'), p['cat'], used)
            if got:
                try:
                    drafts[did]['photo'] = send_url_media(OWNER, got[0], got[1], html_text(p['text']), kb); drafts[did]['kind'] = got[0]; drafts[did]['murl'] = got[1]; used.add(got[1])
                except Exception as e:
                    print('! стоковое медиа не отправилось, делаю карточку:', str(e)[:100]); got = None
            if not got and not tdone:
                png = '/tmp/card_%s.png' % did; make_card(p['cat'], p['card'], png)
                r = send_photo(OWNER, png, html_text(p['text']), kb)
                drafts[did]['photo'] = r['result']['photo'][-1]['file_id']; drafts[did]['kind'] = 'photo'
        except Exception as e:
            print('! картинка не вышла, шлю текстом:', str(e)[:120])
            tg('sendMessage', {'chat_id': OWNER, 'text': 'Черновик %s · %s\n\n%s' % (did, p['cat'], p['text']), 'reply_markup': kb})
    save_drafts(drafts, sha)
    try: tg('sendMessage', {'chat_id': OWNER, 'text': ('🚨 Срочная новость. Если хочешь выпустить сразу, нажми «Опубликовать», затем «▶️ Сейчас».' if MODE == 'urgent' else '✅ Готово: %d черновика выше. Нажми «Опубликовать» или «Отклонить» под каждым.' % len(posts))})
    except Exception: pass
    print('Отправлено на одобрение:', len(posts))


if __name__ == '__main__':
    main()
