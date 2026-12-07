// Trading Pride Club: доступ к Supabase через REST (ключ service_role только на сервере).
const URL_ = () => process.env.SUPABASE_URL;
const KEY = () => process.env.SUPABASE_SERVICE_ROLE_KEY;
const H = (extra) => Object.assign({ apikey: KEY(), Authorization: `Bearer ${KEY()}`, 'Content-Type': 'application/json' }, extra || {});

async function call(method, path, body, prefer) {
  const r = await fetch(`${URL_()}/rest/v1/${path}`, { method, headers: H(prefer ? { Prefer: prefer } : {}), body: body === undefined ? undefined : JSON.stringify(body) });
  const t = await r.text();
  if (!r.ok) throw new Error(`db ${method} ${path.split('?')[0]} ${r.status}: ${t.slice(0, 300)}`);
  return t ? JSON.parse(t) : null;
}
const q = (o) => Object.keys(o).map((k) => `${k}=${encodeURIComponent(o[k])}`).join('&');

module.exports = {
  select: (table, params) => call('GET', `${table}?${q(params || {})}`),
  insert: (table, rows, opts) => call('POST', `${table}${opts && opts.onConflict ? '?on_conflict=' + opts.onConflict : ''}`, rows, `return=representation${opts && opts.merge ? ',resolution=merge-duplicates' : ''}${opts && opts.ignore ? ',resolution=ignore-duplicates' : ''}`),
  update: (table, match, patch) => call('PATCH', `${table}?${q(match)}`, patch, 'return=representation'),
  remove: (table, match) => call('DELETE', `${table}?${q(match)}`, undefined, 'return=representation'),
};
