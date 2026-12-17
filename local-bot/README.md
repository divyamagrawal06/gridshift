# Local WhatsApp bot (demo)

Runs the GridShift chat bot on one laptop through a **regular WhatsApp account**, without AWS or the WhatsApp Business API.

> **Unofficial.** It uses the WhatsApp Web protocol (Baileys). Automating a regular account is against WhatsApp's terms and the number can be banned. Use a spare number. The official path is the Cloud API bot in `backend/app/bots.py`, which needs a verified business and the AWS stack.

## How it works

- `runner.py` runs the deployed bot's own command handler (`handle_message` in `backend/app/bots.py`) and swaps only its storage: workspaces go to `local-bot/data/workspaces.json` instead of DynamoDB. Commands that need the shared AWS store (`link`, `pending`) say they are unavailable.
- `friendly.py` is the conversation people see: the first message asks for **English or हिंदी** (switch any time with *language* / *भाषा*), menus and choices arrive as **tap-to-choose polls**, and every answer ends with suggested next steps. Typed replies work too, in English, Hinglish (*bijli gayi*, *haan*) or Devanagari (*बिजली गई*, *१ घंटा*, *शाम 5 बजे*). It only builds the bot's own commands, so planning is unchanged.
- `bridge.mjs` logs in to WhatsApp as a linked device, passes each private text message (or a tapped poll option) to the runner and sends the replies back as text, chart images or polls. Groups, status updates and your own messages are ignored.

## Run it

```bash
pip install -r backend/requirements.txt      # once
cd local-bot && npm ci                        # once

python local-bot/runner.py                    # terminal 1
node local-bot/bridge.mjs                     # terminal 2: scan the QR code (also saved as local-bot/qr.png)
```

On the bot phone: WhatsApp → Settings → Linked devices → Link a device, and scan the code. After that, anyone who messages that number gets GridShift: send *hi*, choose a language, then tap options (or type *plan my day*, *power gone*, *bijli gayi*). Interactive buttons and lists are a WhatsApp Business API feature and are not shown on regular accounts, so menus are single-choice polls.

The bot answers only while both processes run and the laptop is awake and online. `local-bot/auth/` holds the linked-device login: keep it private; delete it and unlink the device on the phone to log out.
