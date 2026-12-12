# UAE WhatsApp AI Lead Qualifier & Quote Estimator

A 24/7 multilingual WhatsApp Lead Concierge and automated CRM qualification engine built with **FastAPI**, **Pydantic**, and **Meta WhatsApp Cloud API** webhooks—designed for Dubai SMEs in interior fit-out/contracting, clinics, and real estate.

![UAE WhatsApp AI Lead Qualifier Demo](assets/demo-whatsapp.png)

## Key Capabilities

- **24/7 Instant Lead Qualification & Site-Visit Booking:** Engages prospects in **English, Arabic, or Hindi/Urdu**, gathers service scope, UAE location, and AED budget, and schedules consultations automatically.
- **Live CRM Pipeline & Intent Scoring:** Extracts structured lead fields (`Customer Name`, `Service Needed`, `UAE Location`, `Budget in AED`, `1–100 Lead Score`, and `Qualified` status) into a live dashboard.
- **Meta WhatsApp Cloud API Ready (`/webhook`):** Includes full webhook verification (`GET /webhook`) and incoming message processing (`POST /webhook`) ready for production deployment on Render or Railway.
- **One-Click ERP / Sheets Export:** Downloads timestamped `.csv` files (`uae_whatsapp_leads_DD-MM-YYYY_HH-MM-SS.csv`) formatted for **Odoo CRM** or **Google Sheets**.

## Quickstart

```bash
git clone https://github.com/mirzashameer/uae-whatsapp-lead-qualifier.git
cd uae-whatsapp-lead-qualifier
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export GEMINI_API_KEY="your_api_key_here"
uvicorn main:app --reload

plaintext
