// O bot entra mutado por Ctrl+Shift+M, mas o v0.12.28 só "clica" no botão para falar, sem conferir.
const fs = require('fs');
const file = '/app/core/meetings/services/bot/dist/capture-bridge.js';
let code = fs.readFileSync(file, 'utf8');

const anchor = /const setMic = async \(on\) => \{/;
if (!anchor.test(code)) throw new Error('setMic não encontrado');
code = code.replace(anchor, (start) => start + `
        if (platform === 'teams') {
            const button = page.locator('#microphone-button').first();
            const label = () => button.getAttribute('aria-label', { timeout: 2000 }).catch(() => null);
            const before = await label();
            const muted = before === null ? on : /unmute|^ativar|reativar|mic off/i.test(before);
            if (muted === on) await page.keyboard.press('Control+Shift+M').catch(() => {});
            await page.waitForTimeout(400);
            console.log('[bot] mic ' + (on ? 'abrir' : 'fechar') + ': antes=' + before + ' depois=' + (await label()));
            return;
        }`);

// O bot só registra os 80 primeiros caracteres de cada legenda; o ARAY precisa da frase inteira.
const short = '${text.slice(0, 80)}';
if (!code.includes(short)) throw new Error('registro de legenda não encontrado');
code = code.replace(short, '${text.replace(/\\s+/g, " ")}');
fs.writeFileSync(file, code);
