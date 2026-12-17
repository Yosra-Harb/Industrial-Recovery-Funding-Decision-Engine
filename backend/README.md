# IROE backend — tender policy core

This is the first executable IROE slice. It converts a programme notice or
tender into a versioned, testable policy definition and evaluates an immutable
application snapshot against it.

The included Palestinian Federation of Industries policy templates are
**non-authoritative transcriptions of public notices**. They are suitable for
preview and requirements validation only. They must be verified and approved
by the programme owner before any official decision run.

## Run locally

```bash
python -m unittest discover -s tests -v
uvicorn iroe.api:app --app-dir src --reload
```

Useful endpoints:

- `GET /health`
- `GET /v1/policy-templates`
- `GET /v1/policy-templates/{programme_code}`
- `POST /v1/evaluations/preview`

No endpoint in this slice can publish a policy, approve funding, commit a
budget, or make a payment.

