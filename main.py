import os
from pathlib import Path
import json
import httpx
from datetime import datetime
from fastapi import FastAPI, Request, Query, HTTPException
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

app = FastAPI(title="UAE WhatsApp AI Lead Qualifier")

VERIFY_TOKEN = os.environ.get("WHATSAPP_VERIFY_TOKEN", "uae_lead_agent_verify_2026")
WHATSAPP_TOKEN = os.environ.get("WHATSAPP_TOKEN", "")
PHONE_NUMBER_ID = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")

SESSIONS: dict[str, list[dict]] = {}
QUALIFIED_LEADS: list[dict] = []

STORE_FILE = Path("leads.json")

def load_state():
    if STORE_FILE.exists():
        try:
            raw = json.loads(STORE_FILE.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return raw.get("leads", []), raw.get("sessions", {})
        except Exception:
            pass
    return [], {}

def save_state():
    try:
        STORE_FILE.write_text(
            json.dumps({"leads": QUALIFIED_LEADS, "sessions": SESSIONS}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    except Exception:
        pass

QUALIFIED_LEADS, SESSIONS = load_state()

class ChatRequest(BaseModel):
    phone: str = "+971 50 123 4567"
    business_type: str = "Dubai Interior Fit-Out & Contracting"
    message: str

class LeadExtraction(BaseModel):
    reply_message: str = Field(description="Concise, warm WhatsApp reply in the customer's language (English, Arabic, or Hindi), max 3 short sentences, asking at most 1-2 qualifying questions.")
    customer_name: str = Field(description="Customer name if shared, else 'Prospect'")
    service_requested: str = Field(description="Specific service requested, or 'General Inquiry'")
    location_uae: str = Field(description="Dubai/UAE area mentioned (e.g. Marina, Al Quoz, Deira, JVC), or 'Not specified'")
    estimated_budget_aed: str = Field(description="Budget or project scale in AED if mentioned, else 'Pending'")
    lead_status: str = Field(description="'New', 'Qualifying', or 'Qualified' once service, location, and scope/budget are known")
    lead_score: int = Field(description="1 to 100 intent score based on specificity and urgency")

def run_qualifier_agent(phone: str, business_type: str, user_text: str) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is not set in this terminal session.")

    history = SESSIONS.setdefault(phone, [])
    history.append({"role": "Customer", "text": user_text})

    transcript = "\n".join(f"{m['role']}: {m['text']}" for m in history[-10:])
    prompt = f"""
    You are a fast, helpful 24/7 WhatsApp Lead Concierge for a {business_type} company in Dubai, UAE.
    Reply naturally in under 5 seconds (matching English, Arabic, or Hindi/Urdu),
    qualify the prospect by gathering: (1) exact service needed, (2) Dubai/UAE location,
    and (3) approximate size/budget in AED, then offer to book a free site visit or consultation.
    Never mention AI models. Keep replies concise and WhatsApp-friendly.

    Conversation so far:
    {transcript}
    """

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=LeadExtraction,
        ),
    )

    result = json.loads(response.text)
    history.append({"role": "Agent", "text": result["reply_message"]})

    now_str = datetime.now().strftime("%d-%m-%Y %H:%M")
    lead_record = {
        "timestamp": now_str,
        "phone": phone,
        "business_type": business_type,
        "customer_name": result["customer_name"],
        "service_requested": result["service_requested"],
        "location_uae": result["location_uae"],
        "estimated_budget_aed": result["estimated_budget_aed"],
        "lead_status": result["lead_status"],
        "lead_score": result["lead_score"],
    }

    existing_idx = next((i for i, l in enumerate(QUALIFIED_LEADS) if l["phone"] == phone), None)
    if existing_idx is not None:
        QUALIFIED_LEADS[existing_idx] = lead_record
    else:
        QUALIFIED_LEADS.insert(0, lead_record)

    save_state()
    return {"agent": result, "lead": lead_record, "all_leads": QUALIFIED_LEADS}

@app.post("/api/simulate-chat")
async def simulate_chat(payload: ChatRequest):
    return run_qualifier_agent(payload.phone.strip(), payload.business_type, payload.message.strip())

@app.get("/webhook")
async def verify_whatsapp_webhook(
    hub_mode: str = Query(None, alias="hub.mode"),
    hub_verify_token: str = Query(None, alias="hub.verify_token"),
    hub_challenge: str = Query(None, alias="hub.challenge"),
):
    if hub_mode == "subscribe" and hub_verify_token == VERIFY_TOKEN:
        return PlainTextResponse(content=hub_challenge or "", status_code=200)
    raise HTTPException(status_code=403, detail="Webhook verification failed")

@app.post("/webhook")
async def receive_whatsapp_message(request: Request):
    body = await request.json()
    try:
        entry = body["entry"][0]["changes"][0]["value"]
        messages = entry.get("messages", [])
        if not messages:
            return {"status": "ignored"}
        msg = messages[0]
        sender = msg["from"]
        text = msg.get("text", {}).get("body", "")
        if text:
            res = run_qualifier_agent(f"+{sender}", "Dubai SME Services", text)
            if WHATSAPP_TOKEN and PHONE_NUMBER_ID:
                url = f"https://graph.facebook.com/v21.0/{PHONE_NUMBER_ID}/messages"
                headers = {"Authorization": f"Bearer {WHATSAPP_TOKEN}", "Content-Type": "application/json"}
                payload = {"messaging_product": "whatsapp", "to": sender, "type": "text", "text": {"body": res["agent"]["reply_message"]}}
                async with httpx.AsyncClient() as http:
                    await http.post(url, headers=headers, json=payload)
    except Exception:
        pass
    return {"status": "ok"}


@app.get("/api/state")
async def get_state():
    return {"leads": QUALIFIED_LEADS, "sessions": SESSIONS}

@app.get("/", response_class=HTMLResponse)
async def home():
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>UAE WhatsApp AI Lead Qualifier</title>
        <style>
            body { font-family: -apple-system, BlinkMacSystemFont, sans-serif; max-width: 1120px; margin: 28px auto; padding: 16px; background: #0d1117; color: #e6edf3; }
            .grid { display: grid; grid-template-columns: 380px 1fr; gap: 20px; }
            @media (max-width: 860px) { .grid { grid-template-columns: 1fr; } }
            .card { background: #161b22; border: 1px solid #30363d; border-radius: 12px; padding: 20px; }
            h2 { margin: 0 0 6px 0; color: #3fb950; font-size: 20px; }
            h3 { margin: 0; font-size: 16px; }
            select, input { width: 100%; box-sizing: border-box; padding: 9px 11px; border-radius: 6px; border: 1px solid #30363d; background: #0d1117; color: #e6edf3; margin-top: 6px; font-size: 13px; }
            .chat-box { height: 340px; overflow-y: auto; background: #0b141a; border: 1px solid #30363d; border-radius: 10px; padding: 12px; margin: 12px 0; display: flex; flex-direction: column; gap: 8px; }
            .bubble { max-width: 82%; padding: 9px 12px; border-radius: 10px; font-size: 13px; line-height: 1.4; }
            .user { align-self: flex-end; background: #005c4b; color: #e9edef; }
            .bot { align-self: flex-start; background: #202c33; color: #e9edef; }
            .send-row { display: flex; gap: 8px; }
            button { padding: 10px 15px; border-radius: 6px; border: none; font-weight: 600; cursor: pointer; font-size: 13px; }
            .btn-wa { background: #25d366; color: #0b141a; }
            .btn-export { background: #1f6feb; color: white; }
            .btn-export:disabled { background: #21262d; color: #484f58; cursor: not-allowed; }
            table { width: 100%; border-collapse: collapse; margin-top: 14px; font-size: 13px; }
            th, td { padding: 10px; text-align: left; border-bottom: 1px solid #30363d; }
            th { color: #8b949e; }
            .badge { padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 600; white-space: nowrap; display: inline-block; }
            .b-qual { background: rgba(46,160,67,0.18); color: #3fb950; border: 1px solid rgba(46,160,67,0.4); }
            .b-prog { background: rgba(210,153,34,0.18); color: #d29922; border: 1px solid rgba(210,153,34,0.4); }
        </style>
    </head>
    <body>
        <div class="grid">
            <div class="card">
                <h2>WhatsApp Lead Concierge</h2>
                <p style="color:#8b949e; font-size:12px; margin:0 0 10px 0;">24/7 instant response, qualification & site-visit booking</p>
                <select id="bizType">
                    <option value="Dubai Interior Fit-Out & Contracting">Dubai Interior Fit-Out & Contracting</option>
                    <option value="Dubai Dental & Aesthetic Clinic">Dubai Dental & Aesthetic Clinic</option>
                    <option value="Dubai Real Estate & Property Leasing">Dubai Real Estate & Property Leasing</option>
                </select>
                <input id="phoneInput" value="+971 50 482 1904" placeholder="Prospect WhatsApp Number" />
                <div id="chatBox" class="chat-box">
                    <div class="bubble bot">Marhaba! Send a WhatsApp inquiry below (English, Arabic, or Hindi) to test instant lead qualification.</div>
                </div>
                <div class="send-row">
                    <input id="msgInput" style="margin-top:0;" placeholder="e.g. Hi, need office fit-out quote in Business Bay..." onkeydown="if(event.key==='Enter') sendMsg()" />
                    <button id="sendBtn" class="btn-wa" onclick="sendMsg()">Send</button>
                </div>
            </div>

            <div class="card">
                <div style="display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap;">
                    <h3>Live Qualified CRM Pipeline (<span id="leadCount">0</span> Leads)</h3>
                    <button id="exportBtn" class="btn-export" onclick="exportLeads()" disabled>Download CRM CSV (Odoo / Sheets)</button>
                </div>
                <table>
                    <thead>
                        <tr>
                            <th>Captured</th>
                            <th>Prospect</th>
                            <th>Service Needed</th>
                            <th>UAE Location</th>
                            <th>Budget (AED)</th>
                            <th>Score</th>
                            <th>Status</th>
                        </tr>
                    </thead>
                    <tbody id="crmBody">
                        <tr><td colspan="7" style="color:#8b949e; text-align:center;">No leads captured yet. Send a test WhatsApp message on the left.</td></tr>
                    </tbody>
                </table>
            </div>
        </div>

        <script>
            let leads = [];
            async function sendMsg() {
                const input = document.getElementById('msgInput');
                const btn = document.getElementById('sendBtn');
                const box = document.getElementById('chatBox');
                const text = input.value.trim();
                if (!text) return;

                box.innerHTML += `<div class="bubble user">${text}</div>`;
                input.value = '';
                btn.disabled = true;
                const typing = document.createElement('div');
                typing.className = 'bubble bot';
                typing.textContent = 'Typing...';
                box.appendChild(typing);
                box.scrollTop = box.scrollHeight;

                try {
                    const res = await fetch('/api/simulate-chat', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({
                            phone: document.getElementById('phoneInput').value,
                            business_type: document.getElementById('bizType').value,
                            message: text
                        })
                    });
                    const data = await res.json();
                    typing.textContent = res.ok ? data.agent.reply_message : (data.detail || 'Error');
                    if (res.ok) {
                        leads = data.all_leads;
                        renderCRM();
                    }
                } catch (e) {
                    typing.textContent = 'Connection error: ' + e.message;
                }
                btn.disabled = false;
                box.scrollTop = box.scrollHeight;
            }

            function renderCRM(incomingLeads) {
                if (Array.isArray(incomingLeads)) leads = incomingLeads;
                document.getElementById('leadCount').textContent = leads.length;
                document.getElementById('exportBtn').disabled = leads.length === 0;
                document.getElementById('crmBody').innerHTML = leads.map(l => `
                    <tr>
                        <td>${l.timestamp}</td>
                        <td><strong>${l.customer_name}</strong><br><span style="color:#8b949e;font-size:11px;">${l.phone}</span></td>
                        <td>${l.service_requested}</td>
                        <td>${l.location_uae}</td>
                        <td>${l.estimated_budget_aed}</td>
                        <td><strong>${l.lead_score}/100</strong></td>
                        <td><span class="badge ${l.lead_status === 'Qualified' ? 'b-qual' : 'b-prog'}">${l.lead_status}</span></td>
                    </tr>
                `).join('');
            }

            function exportLeads() {
                if (!leads.length) return;
                const headers = ["Timestamp", "Customer Name", "WhatsApp Phone", "Industry", "Service Requested", "UAE Location", "Budget (AED)", "Lead Score", "Status"];
                const rows = leads.map(l => [
                    l.timestamp,
                    '"' + l.customer_name.replace(/"/g, '""') + '"',
                    '="' + l.phone + '"',
                    '"' + l.business_type + '"',
                    '"' + l.service_requested.replace(/"/g, '""') + '"',
                    '"' + l.location_uae + '"',
                    '"' + l.estimated_budget_aed + '"',
                    l.lead_score,
                    l.lead_status
                ].join(","));
                const csv = "data:text/csv;charset=utf-8," + [headers.join(","), ...rows].join("\\n");
                const now = new Date();
                const pad = n => String(n).padStart(2, "0");
                const stamp = `${pad(now.getDate())}-${pad(now.getMonth()+1)}-${now.getFullYear()}_${pad(now.getHours())}-${pad(now.getMinutes())}-${pad(now.getSeconds())}`;
                const a = document.createElement("a");
                a.href = encodeURI(csv);
                a.download = `uae_whatsapp_leads_${stamp}.csv`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
            }
        

window.addEventListener("DOMContentLoaded", async () => {
    try {
        const res = await fetch("/api/state");
        if (!res.ok) return;
        const data = await res.json();
        if (Array.isArray(data.leads) && typeof renderCRM === "function") {
            renderCRM(data.leads);
        }
        const phoneEl = document.getElementById("phoneInput");
        const chatBox = document.getElementById("chatBox");
        if (phoneEl && chatBox && data.sessions) {
            const msgs = data.sessions[phoneEl.value.trim()];
            if (Array.isArray(msgs) && msgs.length) {
                chatBox.innerHTML = "";
                msgs.forEach(m => {
                    const div = document.createElement("div");
                    const isCustomer = m.role === "Customer";
                    div.className = "bubble " + (isCustomer ? "user" : "bot");
                    div.textContent = m.text || "";
                    chatBox.appendChild(div);
                });
                chatBox.scrollTop = chatBox.scrollHeight;
            }
        }
    } catch (e) {}
});

</script>
    </body>
    </html>
    """
