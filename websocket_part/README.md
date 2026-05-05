## WebSocket Server (`websocket_part/`)

Receives text from a phone and forwards it to the Desktop Assistant via WebSocket.

### Files

| File | Role |
|---|---|
| `text_share.py` | Main server — HTTPS on `:8080`, WSS on `:8081` |
| `server.crt` / `server.key` | Self-signed SSL certificate (generate once, see below) |
| `text_share/chatroom.html` | Sender page served to the phone browser |

### Setup

**Step 1 — Generate SSL certificate** (one-time)

```bash
openssl req -x509 -newkey rsa:2048 -keyout server.key -out server.crt -days 365 -nodes
```

**Step 2 — Start the server**

```bash
python text_share.py
```

The terminal will print the local IP and access URLs.

### Usage

1. Phone and PC must be on the **same local network**.
2. On your phone, open: `https://<PC-IP>:8080/chatroom.html`
3. Accept the self-signed certificate warning in the browser.
4. In Desktop Assistant → note window → **抓取WS** → enter `wss://<PC-IP>:8081`
5. Text sent from the phone now appears live in the note.
