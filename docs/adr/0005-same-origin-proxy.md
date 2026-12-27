# 5. One origin for app and API

**Decision.** The browser talks only to the frontend, which forwards `/api` to the API at request time.

**Why.** The refresh cookie can be SameSite=Strict, no CORS rules are needed, and one image works everywhere because the
API's address is not built into it. Operators publish a single port.

**Cost.** One more hop, and client addresses reach the API only through `X-Forwarded-For`. That header is trusted only
when the operator says that a proxy sets it.
