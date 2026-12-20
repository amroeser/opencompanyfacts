# API versioning, deprecation and sunset

The Open Company Facts API keeps its major version in the path (`/v1`). This page is the contract for changing it.
Code: `app/deprecation.py` (registry, decorator, middleware), `app/routers/deprecations.py` (`GET /v1/deprecations`).
Tests: `tests/api/test_deprecation.py`.

## What may change within `/v1`

Additive changes only: new endpoints, new optional query parameters, new response fields, new values in lists
documented as open (for example a new `kind`). Clients must ignore fields they do not know.

Breaking changes are: removing or renaming an endpoint, a parameter or a field, changing a field's type or unit,
changing the meaning of a value. A breaking change ships as a new endpoint (or as `/v2`); the old route or field is
**deprecated** first and removed only after its **sunset** date.

## Timeline

| step | what happens |
| --- | --- |
| deprecation date | the route or field is marked; responses carry the headers below; OpenAPI flags it; `/v1/deprecations` lists it |
| at least 6 months | the old route keeps working unchanged next to its successor |
| sunset date | a retired route answers `410 Gone` (`application/problem+json`, with a `successor` member and the same `Link` headers); a retired field disappears from the response |

The 6 months are a minimum. A sunset is never earlier than announced; it may be postponed.

## Headers

A deprecated **route** answers with:

| header | standard | example |
| --- | --- | --- |
| `Deprecation` | [RFC 9745](https://www.rfc-editor.org/rfc/rfc9745) | `Deprecation: @1793491200` (the deprecation date as a structured-field date, seconds since 1970 UTC) |
| `Sunset` | [RFC 8594](https://www.rfc-editor.org/rfc/rfc8594) | `Sunset: Sat, 01 May 2027 00:00:00 GMT` (only when a sunset date is set) |
| `Link` `rel="successor-version"` | [RFC 5829](https://www.rfc-editor.org/rfc/rfc5829) | `Link: </v1/companies/acme/peers/industry>; rel="successor-version"` (path parameters of the request filled in) |
| `Link` `rel="deprecation"` | RFC 9745 | `Link: </v1/deprecations#get-v1-companies-key-peers>; rel="deprecation"; type="application/json"` |
| `Link` `rel="sunset"` | RFC 8594 | `Link: </v1/deprecations>; rel="sunset"; type="application/json"` |

A deprecated **field** does not deprecate the resource, so there is no `Deprecation` header. The response carries
`Deprecated-Fields: old_name, other` (an Open Company Facts header) and the `Link` with `rel="deprecation"`. In the
OpenAPI document the field's property has `"deprecated": true` and the operation lists it in `x-deprecated-fields`
(name, successor field, dates).

All these headers are exposed to browsers through CORS (`Access-Control-Expose-Headers`).

## OpenAPI

Deprecated operations have `"deprecated": true` and the extensions `x-deprecated-since`, `x-sunset` and
`x-successor`. Code generators turn the flag into compiler warnings.

## Registry: `GET /v1/deprecations`

Every deprecated route and field set, oldest first: `path`, `methods`, `kind` (`route` | `fields`),
`deprecated_since`, `sunset`, `status` (`deprecated` until the sunset date, then `sunset`), `successor`,
`fields` (name and successor field), `reason` (English or German, by `lang` / `Accept-Language`) and the `anchor`
the `rel="deprecation"` link points to.

## For maintainers: marking a route or a field

```python
from app.deprecation import deprecated

@router.get("/v1/companies/{key}/peers", response_model=list[CompanyHit])
@deprecated(since="2026-11-01", sunset="2027-05-01", successor="/v1/companies/{key}/peers/industry",
            reason=("Same-country companies are no peers; use the industry peers.",
                    "Unternehmen desselben Landes sind keine Vergleichsunternehmen; bitte die Branchen-Peers verwenden."))
def peers(key: str): ...

@router.get("/v1/things/{key}", response_model=Thing)
@deprecated(since="2026-12-15", sunset="2027-06-15", fields={"old_name": "name"})   # field -> successor field
def thing(key: str): ...
```

Rules:

- The decorator goes **below** the route decorator. `app.main` calls `deprecation.install(app)` after every router
  is included; nothing else is needed (no header code in the route).
- `sunset` must not be before `since` and should be at least 6 months after it.
- `successor` may use the route's path parameters (`{key}`).
- `gone_after_sunset=False` keeps a route answering after the sunset date (for example while a migration of known
  clients is still running); the headers stay.
- Add a line to `CHANGELOG.md` with the dates. Remove the route and its decorator in the first release after the
  sunset date.

## For clients

- Log or alert on any response with a `Deprecation` or `Deprecated-Fields` header.
- Follow `Link: rel="successor-version"` to the replacement.
- Treat `410 Gone` as final for that route; the problem body names the successor.
