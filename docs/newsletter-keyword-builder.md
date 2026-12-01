# Newsletter keyword builder

The simple newsletter keyword builder uses Kiwi and does not call an LLM.

Install the pinned runtime dependency in the project virtual environment with:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run a rebuild against a reviewed database clone before production:

```powershell
.venv\Scripts\python.exe -m backend.newsletter_keywords --db <database> --build-simple --simple-report <report.json>
```
