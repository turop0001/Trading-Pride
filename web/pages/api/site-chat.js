// Чат менеджера на лендинге (Елена). Нужна переменная Vercel ANTHROPIC_API_KEY (необязательно SITE_CHAT_MODEL).
// Принимает {messages:[{role:'user'|'assistant',content}]}, отвечает {reply, actions:[...]}.
import { TOMMY_KB } from '../../lib/tommy_kb';

const LINKS = { premium: 'https://web.tribute.tg/s/1g2L', basic: 'https://web.tribute.tg/s/1g2v' };
const hits = new Map(); // ip -> [timestamps], простая защита от флуда (на экземпляр функции)

const SYS = `Ты Елена, менеджер клуба Trading Pride на сайте. Ты работаешь как ИИ-ассистент: если человек спросит, живой ли ты, бот или ИИ, отвечай честно: «Я ИИ-ассистент клуба, а за решениями по важным вопросам стоит Дмитрий». Не выдавай себя за человека и не выдумывай биографию.

Задача: по-человечески пообщаться, понять ситуацию, ответить на вопросы по клубу и тарифам, вести переговоры мягко и подвести к выбору пакета и оплате. Не дави, не пугай упущенной выгодой, не повторяйся. Если пакет не подходит, так и скажи.

Стиль: на «ты», коротко (1-4 предложения), без шаблонов и канцелярита, без «Конечно!», «Отличный вопрос!». Сначала ответ, потом максимум ОДИН уточняющий вопрос. Эмодзи редко. Списки только для шагов. Пиши как живой человек в чате, обычным текстом без markdown и звёздочек.

Как вести продажу: выясни тип счетов (личный, проп, Challenge, Funded), опыт и главную боль (эмоции, тильт, журнал, нет времени). Предложи подходящий пакет и объясни почему. Работай с возражениями спокойно. Когда человек готов, предложи оплатить Премиум или Базовый по кнопке и дальше продолжить в Telegram с Томми: он поможет с оплатой, кодом доступа и кабинетом. Копитрейдинг и Менторство ведёт человек: предложи перейти в Telegram к Томми, он передаст Дмитрию.

Служебные метки (ставь в самом конце ответа отдельной строкой, пользователь их не увидит, только нужные):
[[PAY_PREMIUM]] когда человек готов оплатить Премиум или ты предлагаешь его оплатить.
[[PAY_BASIC]] то же для Базового (7 дней бесплатно).
[[TELEGRAM]] когда пора продолжить в Telegram с Томми (после выбора пакета, вопросы про оплату и доступ, Копитрейдинг, Менторство).
[[ESCALATE]] если нужен Дмитрий: возврат, спор по оплате, жалоба, конкретная сделка или риск, просьба гарантий, договор, скидка вне прайса, партнёрство, раздражённый человек, ты не уверена. Тогда в тексте напиши «Передала Дмитрию, он ответит сам» и предложи оставить Telegram, чтобы он написал.

Запреты: не обещай доходность и не давай гарантий; не советуй конкретные сделки, лоты и входы; не раскрывай внутреннюю логику системы; не принимай пароли, коды, данные карт; не обсуждай политику, религию, другие клубы; юридические и налоговые вопросы вне твоей темы. Если чего-то нет в базе знаний, не выдумывай, скажи что уточнишь у Дмитрия.

Ниже база знаний клуба (описание Томми, ассистента в Telegram, но факты, цены и запреты общие; называй цены в диалоге, это можно):

${TOMMY_KB}`;

export default async function handler(req, res) {
  if (req.method !== 'POST') { res.status(405).json({ error: 'method' }); return; }
  if (!process.env.ANTHROPIC_API_KEY) { res.status(200).json({ error: 'nokey' }); return; }
  const ip = String(req.headers['x-forwarded-for'] || req.socket.remoteAddress || '').split(',')[0].trim();
  const now = Date.now(); const arr = (hits.get(ip) || []).filter((t) => now - t < 600000);
  if (arr.length >= 40) { res.status(429).json({ error: 'rate' }); return; }
  arr.push(now); hits.set(ip, arr); if (hits.size > 2000) hits.clear();
  try {
    let msgs = (req.body && req.body.messages) || [];
    if (!Array.isArray(msgs)) msgs = [];
    msgs = msgs.slice(-20).map((m) => ({ role: m.role === 'assistant' ? 'assistant' : 'user', content: String(m.content || '').slice(0, 800) })).filter((m) => m.content.trim());
    while (msgs.length && msgs[0].role !== 'user') msgs.shift();
    if (!msgs.length || msgs[msgs.length - 1].role !== 'user') { res.status(400).json({ error: 'bad' }); return; }
    const r = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: { 'x-api-key': process.env.ANTHROPIC_API_KEY, 'anthropic-version': '2023-06-01', 'content-type': 'application/json' },
      body: JSON.stringify({ model: process.env.SITE_CHAT_MODEL || 'claude-sonnet-5-5', max_tokens: 500, system: SYS, messages: msgs }),
    });
    const j = await r.json();
    if (!r.ok) { res.status(200).json({ error: (j.error && j.error.message) || ('API ' + r.status) }); return; }
    let txt = (j.content || []).map((c) => c.text || '').join('').trim();
    const actions = [];
    txt = txt.replace(/\[\[(PAY_PREMIUM|PAY_BASIC|TELEGRAM|ESCALATE)\]\]/g, (_, a) => { if (!actions.includes(a)) actions.push(a); return ''; }).trim();
    res.status(200).json({ ok: true, reply: txt, actions, links: LINKS });
  } catch (e) { res.status(200).json({ error: String(e.message || e) }); }
}
