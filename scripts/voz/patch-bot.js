const fs = require('fs');
const file = '/app/core/meetings/services/bot/dist/capture-bridge.js';
let code = fs.readFileSync(file, 'utf8');

// O bot só registra os 80 primeiros caracteres de cada legenda; o ARAY precisa da frase inteira.
const short = '${text.slice(0, 80)}';
if (!code.includes(short)) throw new Error('registro de legenda não encontrado');
code = code.replace(short, '${text.replace(/\\s+/g, " ")}');
fs.writeFileSync(file, code);
