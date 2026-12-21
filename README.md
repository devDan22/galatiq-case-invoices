# Invoice Processing Automation

## Setup & Running

**1. Create and activate a virtual environment**
```bash
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
```

**2. Install dependencies**
```bash
pip install -r requirements.txt
```

**3. Export your xAI Grok API key**
```bash
export GROK_API_KEY=xai-...   # Windows: set GROK_API_KEY=xai-...
```

**4. Run an invoice**
```bash
python main.py --invoice_path=data/invoices/invoice_1001.txt
```

**5. Run the full test suite against all invoices**
```bash
python tests/test_ingestion_validation.py
```

Supported formats: `.txt`, `.pdf`, `.json`, `.csv`, `.xml`
