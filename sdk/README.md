# Open Company Facts SDKs

These clients are generated from `openapi.json`, which is the `/v1/openapi.json` spec of build 1.4.0. Do not edit the generated code by hand. To regenerate it, run the commands in §7. The webhook endpoints and models (`/v1/admin/webhooks*`: signal event types, filter fields, `GET /v1/admin/webhooks/events`) were regenerated later from the current spec with the same generator and config; the TypeScript client still has the older webhook types.

| Language | Folder | Generator |
|---|---|---|
| Python (package `opencompanyfacts`) | `python/` | openapi-python-client 0.24.3 |
| TypeScript (`@opencompanyfacts/sdk`) | `typescript/` | @hey-api/openapi-ts 0.64.15 with client-fetch |

```python
from opencompanyfacts import AuthenticatedClient, Client
from opencompanyfacts.api.companies import autocomplete_v1_companies_autocomplete_get as autocomplete

client = Client(base_url="https://api.example.edu")  # anonymous
# keyed: AuthenticatedClient(base_url=..., token=os.environ["OPENCOMPANYFACTS_API_KEY"], prefix="", auth_header_name="X-API-Key")
hits = autocomplete.sync(client=client, q="siemens")
```

```ts
import { client, autocompleteV1CompaniesAutocompleteGet } from '@opencompanyfacts/sdk'
client.setConfig({ baseUrl: 'https://api.example.edu', headers: { 'X-API-Key': process.env.OPENCOMPANYFACTS_API_KEY! } })
const { data } = await autocompleteV1CompaniesAutocompleteGet({ query: { q: 'siemens' } })
```

Keep keys in environment variables. Never put a key in code or in a URL.

## Command line (`ocf`)

`python/ocf_cli/` is a hand-written command-line client on top of the generated Python client (it is not generated, and a regeneration of `python/opencompanyfacts/` leaves it alone). `pip install ./sdk/python` installs the `ocf` command:

```bash
export OCF_API_URL=https://api.example.edu OCF_API_KEY=...   # key optional, sent as X-API-Key
ocf search siemens --country DE
ocf financials asml-holding-n-v --statement IS --as-of 2024-03-31 --csv
ocf financials asml-holding-n-v --long --csv     # one row per value with source filing, concept, known_from
ocf ratios asml-holding-n-v --json
ocf peers asml-holding-n-v
ocf export asml-holding-n-v --out ./asml         # company.json, financials.csv, ratios.csv, filings.csv
```

Other commands: `company`, `news`, `prices` (display only, never redistribute), `filings`, `export --snapshots`. Exit codes: 0 ok, 1 API or network error, 2 usage, 3 not found.

Known gap: openapi-python-client 0.24.3 cannot resolve two schemas whose names collide between routers (`Manager` and `app__routers__market__Position`). It drops them, so the Python client returns raw JSON for the endpoints that use them. Renaming those models in their routers would fix this.
