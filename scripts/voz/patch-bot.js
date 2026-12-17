const fs = require('fs');
const file = '/app/core/meetings/services/bot/dist/capture-bridge.js';
let code = fs.readFileSync(file, 'utf8');

// No Teams, o clique original não abre o microfone do convidado; o atalho Ctrl+Shift+M abre.
const anchor = /const setMic = async \(on\) => \{/;
if (!anchor.test(code)) throw new Error('setMic não encontrado');
code = code.replace(anchor, (start) => `let micOpen = false; // o bot entra mutado
    ` + start + `
        if (platform === 'teams') {
            if (on !== micOpen) {
                micOpen = on;
                await page.keyboard.press('Control+Shift+M').catch(() => {});
                await page.waitForTimeout(400);
                console.log('[bot] mic ' + (on ? 'aberto' : 'fechado') + ' (Ctrl+Shift+M)');
            }
            return;
        }`);

// O bot só registra os 80 primeiros caracteres de cada legenda; o ARAY precisa da frase inteira.
const short = '${text.slice(0, 80)}';
if (!code.includes(short)) throw new Error('registro de legenda não encontrado');
code = code.replace(short, '${text.replace(/\\s+/g, " ")}');
fs.writeFileSync(file, code);
