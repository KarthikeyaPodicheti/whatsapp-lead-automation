#!/usr/bin/env node
/**
 * WhatsApp Bridge — Baileys-based WhatsApp Web bridge
 *
 * Features:
 * - Connects to WhatsApp via Baileys (multi-device)
 * - Maintains LID (login ID) → phone number mapping for dedup
 * - Routes incoming messages as JSON webhooks to the AI closer
 * - Exposes /send and /health endpoints
 * - Auto-reconnects on disconnect
 */
const { Boom } = require('@hapi/boom');
const { default: makeWASocket, useMultiFileAuthState, DisconnectReason, makeInMemoryStore } = require('@whiskeysockets/baileys');
const http = require('http');
const path = require('path');
const fs = require('fs');
const pino = require('pino')();

// ─── Configuration ────────────────────────────────────────────────────
const BASE_DIR = path.resolve(__dirname, '..');
const SESSION_DIR = path.join(BASE_DIR, 'session');
const STATE_FILE = path.join(BASE_DIR, 'reply_state.json');
const WEBHOOK_URL = 'http://127.0.0.1:3001';  // webhook_receiver.py
const BRIDGE_PORT = 3000;

// Ensure directories exist
if (!fs.existsSync(SESSION_DIR)) fs.mkdirSync(SESSION_DIR, { recursive: true });

// ─── LID → Phone mapping ──────────────────────────────────────────────
// LIDs (Login IDs) are WhatsApp's internal user identifiers.
// We maintain a mapping from LID to phone number so the AI closer
// can associate messages with leads regardless of LID changes.
const LID_PHONE_MAP = new Map();
const PHONE_LID_MAP = new Map();

function loadLidMap() {
    const lidFile = path.join(BASE_DIR, 'lid_phone_map.json');
    try {
        if (fs.existsSync(lidFile)) {
            const data = JSON.parse(fs.readFileSync(lidFile, 'utf-8'));
            for (const [lid, phone] of Object.entries(data)) {
                LID_PHONE_MAP.set(lid, phone);
                PHONE_LID_MAP.set(phone, lid);
            }
            console.log(`[bridge] Loaded ${LID_PHONE_MAP.size} LID mappings`);
        }
    } catch (e) {
        console.error('[bridge] Failed to load LID map:', e.message);
    }
}

function saveLidMap() {
    const lidFile = path.join(BASE_DIR, 'lid_phone_map.json');
    try {
        const data = Object.fromEntries(LID_PHONE_MAP.entries());
        fs.writeFileSync(lidFile, JSON.stringify(data, null, 2));
    } catch (e) {
        console.error('[bridge] Failed to save LID map:', e.message);
    }
}

function updateLidMap(lid, jid) {
    // Extract phone from JID: 919999999999@s.whatsapp.net
    const parts = jid.split('@');
    if (parts.length < 2) return;
    const phone = parts[0].replace(/[^0-9]/g, '');
    if (!phone || phone.length < 10) return;

    const oldLid = PHONE_LID_MAP.get(phone);
    const oldPhone = LID_PHONE_MAP.get(lid);

    if (oldLid !== lid || oldPhone !== phone) {
        if (oldLid) {
            LID_PHONE_MAP.delete(oldLid);
            console.log(`[bridge] Updated LID mapping: ${oldLid} → ${lid} for ${phone}`);
        }
        if (oldPhone) {
            PHONE_LID_MAP.delete(oldPhone);
        }
        LID_PHONE_MAP.set(lid, phone);
        PHONE_LID_MAP.set(phone, lid);
        saveLidMap();
        console.log(`[bridge] LID mapped: ${lid} ↔ ${phone}`);
    }
}

// ─── Bridge State ─────────────────────────────────────────────────────
let sock = null;
let isConnected = false;
let startTime = Date.now();
let messagesProcessed = 0;
let messagesSent = 0;

// ─── Webhook Forwarding ───────────────────────────────────────────────
function forwardToWebhook(event) {
    const data = JSON.stringify(event);
    const options = {
        hostname: '127.0.0.1',
        port: 3001,
        path: '/',
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'Content-Length': Buffer.byteLength(data),
        },
        timeout: 5000,
    };
    const req = http.request(options, (res) => {
        let body = '';
        res.on('data', chunk => body += chunk);
        res.on('end', () => {
            messagesProcessed++;
        });
    });
    req.on('error', (err) => {
        // Webhook receiver might not be running — that's okay
    });
    req.write(data);
    req.end();
}

// ─── Message Handling ─────────────────────────────────────────────────
function handleMessage(msg) {
    if (!msg.key) return;
    const chatId = msg.key.remoteJid;
    const isGroup = chatId && chatId.endsWith('@g.us');
    const isFromMe = msg.key.fromMe;

    // Only process incoming individual messages
    if (isGroup || isFromMe || !chatId) return;

    // Only WhatsApp contact messages
    if (!chatId.endsWith('@s.whatsapp.net')) return;

    const messageContent = msg.message?.conversation
        || msg.message?.extendedTextMessage?.text
        || '';

    if (!messageContent.trim()) return;

    const senderName = msg.pushName || 'Unknown';
    const senderId = chatId.replace(/[^0-9]/g, '').slice(-10);
    const messageId = msg.key.id || '';

    // Update LID mapping
    updateLidMap(senderId, chatId);

    // Build webhook event
    const event = {
        messageId: messageId,
        chatId: chatId,
        senderName: senderName,
        senderNumber: senderId,
        senderId: senderId,
        body: messageContent,
        conversation: messageContent,
        timestamp: msg.messageTimestamp || Date.now(),
    };

    console.log(`[bridge] Incoming from ${senderName} (${senderId}): ${messageContent.slice(0, 60)}`);
    forwardToWebhook(event);
}

// ─── WhatsApp Connection ──────────────────────────────────────────────
async function startBridge() {
    loadLidMap();

    const { state, saveCreds } = await useMultiFileAuthState(SESSION_DIR);

    sock = makeWASocket({
        auth: state,
        printQRInTerminal: true,
        logger: pino,
        browser: ['WhatsApp Lead Automation', 'Chrome', '1.0.0'],
        markOnlineOnConnect: true,
        syncFullHistory: false,
        generateHighQualityLinkPreview: false,
    });

    // Save auth state changes
    sock.ev.on('creds.update', saveCreds);

    // Handle connection updates
    sock.ev.on('connection.update', (update) => {
        const { connection, lastDisconnect, qr } = update;

        if (qr) {
            console.log('\n[bridge] ════════════════════════════════');
            console.log('[bridge] ═ SCAN QR CODE IN WHATSAPP ═══');
            console.log('[bridge] ════════════════════════════════\n');
        }

        if (connection === 'close') {
            const shouldReconnect = lastDisconnect?.error?.output?.statusCode !== DisconnectReason.loggedOut;
            console.log(`[bridge] Connection closed. Reconnect: ${shouldReconnect}`);
            isConnected = false;

            if (shouldReconnect) {
                setTimeout(startBridge, 5000);
            } else {
                console.log('[bridge] Logged out. Delete session dir and restart to re-pair.');
            }
        } else if (connection === 'open') {
            isConnected = true;
            startTime = Date.now();
            console.log('[bridge] ✅ WhatsApp connected successfully!');
            console.log(`[bridge] Bridge running on http://127.0.0.1:${BRIDGE_PORT}`);
        }
    });

    // Handle incoming messages
    sock.ev.on('messages.upsert', (m) => {
        for (const msg of m.messages) {
            handleMessage(msg);
        }
    });

    // Handle presence updates (optional)
    sock.ev.on('presence.update', () => {});
}

// ─── HTTP Server for /send and /health ─────────────────────────────────
function createHttpServer() {
    const server = http.createServer((req, res) => {
        // CORS headers
        res.setHeader('Access-Control-Allow-Origin', '*');
        res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
        res.setHeader('Access-Control-Allow-Headers', 'Content-Type');

        if (req.method === 'OPTIONS') {
            res.writeHead(204);
            res.end();
            return;
        }

        // ── Health Check ──────────────────────────────────────────────
        if (req.url === '/health') {
            const uptime = Math.floor((Date.now() - startTime) / 1000);
            res.writeHead(200, { 'Content-Type': 'application/json' });
            res.end(JSON.stringify({
                status: isConnected ? 'connected' : 'disconnected',
                uptime: uptime,
                messagesProcessed: messagesProcessed,
                messagesSent: messagesSent,
                lidMappings: LID_PHONE_MAP.size,
                timestamp: new Date().toISOString(),
            }));
            return;
        }

        // ── Send Message ──────────────────────────────────────────────
        if (req.url === '/send' && req.method === 'POST') {
            let body = '';
            req.on('data', chunk => body += chunk);
            req.on('end', async () => {
                try {
                    const data = JSON.parse(body);
                    const chatId = data.chatId;
                    const message = data.message;

                    if (!chatId || !message) {
                        res.writeHead(400, { 'Content-Type': 'application/json' });
                        res.end(JSON.stringify({ success: false, error: 'Missing chatId or message' }));
                        return;
                    }

                    if (!sock || !isConnected) {
                        res.writeHead(503, { 'Content-Type': 'application/json' });
                        res.end(JSON.stringify({ success: false, error: 'Bridge not connected' }));
                        return;
                    }

                    const result = await sock.sendMessage(chatId, { text: message });
                    messagesSent++;

                    if (result) {
                        // Update LID mapping from the send
                        updateLidMap(chatId.replace(/[^0-9]/g, '').slice(-10), chatId);
                    }

                    res.writeHead(200, { 'Content-Type': 'application/json' });
                    res.end(JSON.stringify({ success: true, id: result?.key?.id || null }));
                } catch (err) {
                    console.error('[bridge] Send error:', err.message);
                    res.writeHead(500, { 'Content-Type': 'application/json' });
                    res.end(JSON.stringify({ success: false, error: err.message }));
                }
            });
            return;
        }

        // ── 404 ────────────────────────────────────────────────────────
        res.writeHead(404, { 'Content-Type': 'application/json' });
        res.end(JSON.stringify({ error: 'Not found' }));
    });

    server.listen(BRIDGE_PORT, '127.0.0.1', () => {
        console.log(`[bridge] HTTP server on http://127.0.0.1:${BRIDGE_PORT}`);
    });

    server.on('error', (err) => {
        console.error('[bridge] HTTP server error:', err.message);
    });
}

// ─── Main ──────────────────────────────────────────────────────────────
async function main() {
    console.log('╔══════════════════════════════════════╗');
    console.log('║   WhatsApp Lead Automation Bridge    ║');
    console.log('╚══════════════════════════════════════╝');

    createHttpServer();
    await startBridge();
}

main().catch(err => {
    console.error('[bridge] Fatal error:', err);
    process.exit(1);
});
