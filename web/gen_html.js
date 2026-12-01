// Собирает lib/html.js из private/*.html. Запускать после правки страниц: node gen_html.js
const fs = require('fs');
const W = fs.readFileSync(__dirname + '/private/_rg_widget.html', 'utf8');
const WP = fs.readFileSync(__dirname + '/private/_prop_widget.html', 'utf8');
const inj = (s) => s.split('<!--RG_WIDGET-->').join(W).split('<!--PROP_WIDGET-->').join(WP);
const out = { pult: inj(fs.readFileSync(__dirname + '/private/pult.html', 'utf8')), friend: inj(fs.readFileSync(__dirname + '/private/friend.html', 'utf8')), ladder: fs.readFileSync(__dirname + '/private/ladder.html', 'utf8'), cabinet: fs.readFileSync(__dirname + '/private/cabinet.html', 'utf8') };
fs.writeFileSync(__dirname + '/lib/html.js', '// СГЕНЕРИРОВАНО gen_html.js из private/*.html — не править руками\nmodule.exports = ' + JSON.stringify(out) + ';\n');
