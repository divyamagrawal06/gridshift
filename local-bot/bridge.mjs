// WhatsApp bridge for the local GridShift bot, using a regular WhatsApp account through Baileys
// (the WhatsApp Web protocol). Each private text message, or a tap on one of the bot's menu polls, is
// passed to runner.py and the replies are sent back as text, images or tap-to-choose polls.
// Groups, status updates and your own messages are ignored.
//
// Unofficial: automating a regular account is against WhatsApp's terms and the number can be banned.
// Use a spare number. The bot only runs while this script and runner.py are running.
//
//   node local-bot/bridge.mjs        then scan the QR code: WhatsApp > Linked devices > Link a device
import makeWASocket, { DisconnectReason, fetchLatestBaileysVersion, getAggregateVotesInPollMessage, useMultiFileAuthState } from '@whiskeysockets/baileys';
import pino from 'pino';
import qrcode from 'qrcode-terminal';
import QRCode from 'qrcode';
import { readdirSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const RUNNER = process.env.GRIDSHIFT_RUNNER_URL ?? 'http://127.0.0.1:8765/message';
const AUTH_DIR = path.join(here, 'auth'); // the linked-device session; keep it private, never commit it
const QR_FILE = path.join(here, 'qr.png'); // the same QR as an image, for screens where the terminal one is hard to scan
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));

// Polls the bot sent, so votes on them can be decoded: poll message id -> { jid, message, last }.
const polls = new Map();
const MAX_POLLS = 500;

async function askRunner(user, text) {
  const response = await fetch(RUNNER, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ user, text }) });
  if (!response.ok) throw new Error(`runner returned ${response.status}`);
  return response.json();
}

async function start() {
  const { state, saveCreds } = await useMultiFileAuthState(AUTH_DIR);
  const { version } = await fetchLatestBaileysVersion();
  const sock = makeWASocket({
    version, auth: state, logger: pino({ level: 'silent' }), markOnlineOnConnect: false,
    getMessage: async key => polls.get(key.id)?.message, // needed to decrypt votes on our polls
  });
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
      if (loggedOut) {
        // The saved login is no longer valid: clear it, so the next start (or the server's restart) shows a new QR code.
        for (const file of readdirSync(AUTH_DIR)) rmSync(path.join(AUTH_DIR, file), { recursive: true, force: true });
        console.log('Logged out from the phone. Run the bot again and scan the new QR code to link.');
        process.exit(1);
      } else { console.log('Connection dropped, reconnecting...'); start(); }
    }
  });

  // One incoming message (typed, or a tapped poll option) -> the runner -> the replies, in order.
  async function answer(jid, text) {
    try {
      await sock.sendPresenceUpdate('composing', jid);
      const { messages: replies = [] } = await askRunner(jid.split('@')[0], text);
      for (const reply of replies) {
        await sleep(700 + Math.random() * 900); // a human-like pause between messages
        if (reply.image) {
          await sock.sendMessage(jid, { image: Buffer.from(reply.image, 'base64'), caption: reply.caption?.slice(0, 1000) });
        } else if (reply.poll) {
          const options = reply.poll.options.slice(0, 12).map(o => String(o).slice(0, 100));
          const sent = await sock.sendMessage(jid, { poll: { name: String(reply.poll.name).slice(0, 255), values: options, selectableCount: 1 } });
          if (sent?.key?.id) {
            polls.set(sent.key.id, { jid, message: sent.message, last: null });
            if (polls.size > MAX_POLLS) polls.delete(polls.keys().next().value);
          }
        } else if (reply.text) {
          await sock.sendMessage(jid, { text: reply.text });
        }
      }
      await sock.sendPresenceUpdate('paused', jid);
    } catch {
      // Log only that something failed, never the message or the number.
      console.log('A message could not be answered. Is runner.py running?');
    }
  }

  sock.ev.on('messages.upsert', async ({ messages, type }) => {
    if (type !== 'notify') return;
    for (const msg of messages) {
      const jid = msg.key.remoteJid ?? '';
      if (msg.key.fromMe || !jid || jid.endsWith('@g.us') || jid === 'status@broadcast' || jid.endsWith('@newsletter')) continue;
      const text = msg.message?.conversation ?? msg.message?.extendedTextMessage?.text;
      if (!text?.trim()) continue;
      await sock.readMessages([msg.key]);
      await answer(jid, text);
    }
  });

  // A tap on one of the bot's polls arrives as a poll update: treat the chosen option as the reply.
  sock.ev.on('messages.update', async updates => {
    for (const { key, update } of updates) {
      if (!update?.pollUpdates || !polls.has(key.id)) continue;
      const poll = polls.get(key.id);
      // Votes can arrive as plain Uint8Arrays, which Baileys then reports as an option called "Unknown".
      const pollUpdates = update.pollUpdates.map(u => (u.vote ? { ...u, vote: { ...u.vote, selectedOptions: (u.vote.selectedOptions ?? []).map(o => Buffer.from(o)) } } : u));
      const votes = getAggregateVotesInPollMessage({ message: poll.message, pollUpdates });
      const chosen = votes.find(option => option.voters.length > 0)?.name;
      if (!chosen || chosen === poll.last) continue; // ignore un-votes and repeats
      poll.last = chosen;
      await answer(poll.jid, chosen);
    }
  });
}

start();
