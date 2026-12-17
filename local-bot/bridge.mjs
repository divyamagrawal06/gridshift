// WhatsApp bridge for the local GridShift bot, using a regular WhatsApp account through Baileys
// (the WhatsApp Web protocol). Each private text message is passed to runner.py and the reply is
// sent back. Groups, status updates and your own messages are ignored.
//
// Unofficial: automating a regular account is against WhatsApp's terms and the number can be banned.
// Use a spare number. The bot only runs while this script and runner.py are running.
//
//   node local-bot/bridge.mjs        then scan the QR code: WhatsApp > Linked devices > Link a device
import makeWASocket, { DisconnectReason, fetchLatestBaileysVersion, useMultiFileAuthState } from '@whiskeysockets/baileys';
import pino from 'pino';
import qrcode from 'qrcode-terminal';
import QRCode from 'qrcode';
import { rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const RUNNER = process.env.GRIDSHIFT_RUNNER_URL ?? 'http://127.0.0.1:8765/message';
const AUTH_DIR = path.join(here, 'auth'); // the linked-device session; keep it private, never commit it
const QR_FILE = path.join(here, 'qr.png'); // the same QR as an image, for screens where the terminal one is hard to scan
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

async function askRunner(user, text) {
  const response = await fetch(RUNNER, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user, text }) });
  if (!response.ok) throw new Error(`runner returned ${response.status}`);
  return response.json();
}

async function start() {
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  const { version } = await fetchLatestBaileysVersion();
  const sock = makeWASocket({ version, auth: state, logger: pino({ level: 'silent' }), markOnlineOnConnect: false });
  sock.ev.on('creds.update', saveCreds);

  sock.ev.on('connection.update', ({ connection, lastDisconnect, qr }) => {
    if (qr) {
      console.log('\nScan this with WhatsApp on the bot phone: Settings > Linked devices > Link a device\n');
      qrcode.generate(qr, { small: true });
      QRCode.toFile(QR_FILE, qr, { width: 420, margin: 2 }).then(() => console.log(`QR image saved to ${QR_FILE} (it refreshes about every 20 seconds).`)).catch(() => {});
    }
    if (connection === 'open') { rmSync(QR_FILE, { force: true }); console.log('Connected. GridShift is answering WhatsApp messages. Press Ctrl+C to stop.'); }
    if (connection === 'close') {
      const loggedOut = lastDisconnect?.error?.output?.statusCode === DisconnectReason.loggedOut;
      if (loggedOut) console.log('Logged out from the phone. Delete local-bot/auth and run again to link.');
      else { console.log('Connection dropped, reconnecting...'); start(); }
    }
  });

  sock.ev.on('messages.upsert', async ({ messages, type }) => {
    if (type !== 'notify') return;
    for (const msg of messages) {
      const jid = msg.key.remoteJid ?? '';
      if (msg.key.fromMe || !jid || jid.endsWith('@g.us') || jid === 'status@broadcast' || jid.endsWith('@newsletter')) continue;
      const text = msg.message?.conversation ?? msg.message?.extendedTextMessage?.text;
      if (!text?.trim()) continue;
      try {
        await sock.readMessages([msg.key]);
        await sock.sendPresenceUpdate('composing', jid);
        const { messages: replies = [] } = await askRunner(jid.split('@')[0], text);
        for (const reply of replies) {
          await sleep(800 + Math.random() * 1200); // a human-like pause between messages
          if (reply.image) await sock.sendMessage(jid, { image: Buffer.from(reply.image, 'base64'), caption: reply.caption?.slice(0, 1000) });
          else if (reply.text) await sock.sendMessage(jid, { text: reply.text });
        }
        await sock.sendPresenceUpdate('paused', jid);
      } catch {
        // Log only that something failed, never the message or the number.
        console.log('A message could not be answered. Is runner.py running?');
      }
    }
  });
}

start();
