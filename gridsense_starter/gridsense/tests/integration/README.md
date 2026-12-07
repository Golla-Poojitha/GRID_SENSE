# Integration tests

These tests target a running Compose stack; they do not start or delete containers themselves. The medallion tests verify the Bronze manifest, retry-safe Silver records, candidate-only training, and versioned Gold outputs. The RAG tests exercise the Knowledge API through its documented `/api/v1/ask` endpoint.

From the repository root, with the stack running and the API token set in the current PowerShell session:

```powershell
cd gridsense_starter\gridsense
python -m pip install -r tests\integration\requirements.txt
$env:DATABASE_URL = "postgresql://gridsense:<url-encoded-password>@localhost:5432/gridsense"
$env:AZURE_STORAGE_CONNECTION_STRING = "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;"
$env:BLOB_CONTAINER = "gridsense-bronze"
$env:KNOWLEDGE_API_URL = "http://localhost:8003"
$env:INTEGRATION_BEARER_TOKEN = "<test-token>"
python -m pytest tests\integration -q
```

Do not put a live token or production password in this file or in source control. The RAG checks are black-box contract tests: the Knowledge squad must make the service satisfy them as its implementation lands.
