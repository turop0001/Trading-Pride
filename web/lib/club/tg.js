// Telegram: отправка сообщений ботом клуба. CLUB_TG_DRY=1 печатает вместо отправки (для тестов).
const TOK = () => process.env.CLUB_BOT_TOKEN || '';
async function tg(method, body) {
  if (process.env.CLUB_TG_DRY) { console.log('[tg]', method, JSON.stringify(body).slice(0, 300)); return { ok: true, result: { message_id: 1 } }; }
  const r = await fetch(`https://api.telegram.org/bot${TOK()}/${method}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  return r.json();
}
const send = (chat_id, text, extra) => tg('sendMessage', Object.assign({ chat_id, text, disable_web_page_preview: true }, extra || {}));
const edit = (chat_id, message_id, text, extra) => tg('editMessageText', Object.assign({ chat_id, message_id, text, disable_web_page_preview: true }, extra || {}));
const answer = (id, text) => tg('answerCallbackQuery', { callback_query_id: id, text: text || '' });
const kb = (rows) => ({ reply_markup: { inline_keyboard: rows } });
module.exports = { tg, send, edit, answer, kb };
