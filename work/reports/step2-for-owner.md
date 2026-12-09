## 2. Create the client (dashboard, project owner)

1. Sign in as an owner of the project and open [Settings → API keys](https://cloud.browser-use.com/settings?tab=api-keys). In the EU, use `https://cloud.eu.browser-use.com/settings?tab=api-keys`.
2. In the part **OAuth clients**, below the key list, click **New OAuth client**.
3. **Name**: `oauth test client`.
4. Click the tab **Public key**, and paste the line of JSON from step 1 into the field **Public key**.
5. Click **Change permissions**, then click the ready set **Browsers only**. The group **Browsers** shows "3 of 8".
6. Open the group **Browsers**, and also tick **See the list of browsers (ID, status, and times)** (`browsers:list`).
7. Open the group **Other**, and tick **Read the audit log of the project: who did what, with which key** (`audit:read`).
8. **Resource access**: leave **Own**. **IP ranges**: leave empty.
9. **Requests per minute**: `60`. **Concurrent browsers**: `1`. If the form does not show these 2 fields, continue.
10. Click **New OAuth client** at the bottom. The dialog **OAuth client created** shows the **Client ID**, which starts with `boc_`. Copy it.

The client ID is not a secret. There is no client secret.

Public key from step 1 (1 line of JSON):

```json
{"kty": "EC", "crv": "P-256", "alg": "ES256", "use": "sig", "x": "qxtI2DOB6MqaaJP4k_oYgopf5wC4w7q2wSRS7g99J2I", "y": "X_tX3mNuSdWGSgC665TkdXbXxBG8a2IKVXnjDqvI_I0"}
```

My script uses the US region.
