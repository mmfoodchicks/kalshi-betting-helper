"""Guards for the website's login and its protections (2026-12-16; section SEC; app.py's request gate).

The owner (2026-12-16, "Vigil -- Full Privacy and Security Hardening"): "Require server-side authentication for every
sensitive page and API endpoint ... Ensure production fails closed if authentication is missing or misconfigured.
Audit trusted-IP exceptions, remember-me cookies, workflow tokens and any bypass possibilities ... Implement
reasonable login attempt rate limiting ... Keep public health checks minimal ... Prevent search engine indexing ...
Add regression guards for unauthorized reads, writes, downloads, missing authentication configuration, invalid
tokens and accidental public exposure."

  SEC1  every route the app serves, by every method it takes, answers 401 with no credentials -- pages, the API,
        writes, downloads and the static files -- except the two probes, /healthz ("ok", nothing else) and
        /robots.txt (disallow all); the gate is the first before_request that can answer
  SEC2  wrong credentials of every kind are refused on every route: a wrong token, a wrong password, a wrong user, a
        forged or expired remember cookie, a non-Basic Authorization header; the right password gets in and is
        remembered (HttpOnly, SameSite=Lax, Secure on a production host even behind plain HTTP)
  SEC3  production fails closed: no password (or a blank one) on Render or VIGIL_PRODUCTION answers 503 on every route
        with the probes still up; VIGIL_ALLOW_OPEN no longer opens it; the token does not open it; a dev box is open
  SEC4  no address is trusted on a production host (VIGIL_TRUSTED_IPS ignored there; a forged X-Forwarded-For opened
        a dev box that set it, never production)
  SEC5  cross-site requests: a page on another site cannot POST as the owner (Sec-Fetch-Site cross-site / same-site,
        a foreign or "null" Origin), nor load a page as a subresource; a link the owner taps (top-level navigation)
        and the page's own requests pass; the token is exempt; an open dev box refuses them too
  SEC6  every answer -- 200, 401, 403, 429, 503, the probes -- carries X-Robots-Tag noindex and the hardening headers
  SEC7  failed logins: 10 wrong passwords from an address block it (the right password too) with Retry-After, the
        block doubles, another address and the cookie and the token still get in, a visit with no credentials is no
        failure, a success clears the count, 60 failures over every address block all password attempts, the ledger
        never names an address, the table is bounded
  SEC8  owner-only answers refuse the automation token; the security status and version answers carry no secret and no
        address
  SEC10 ProxyFix's one hop pinned; the counts' file beside the ledger; the API and /logout never a cross-site page
  SEC9  nothing private is tracked by git: the PC's config and caches, the owner's budget, his AI questions, the
        databases, .env, standings exports -- and no tracked file holds a credential-shaped string

Self-registered (tests/guards_auto_*.py, the AUTO section); also runs alone:

    python3 tests/guards_auto_security.py      # exits 1 on any failed check
"""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("VIGIL_NO_BG", "1")
_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, _ROOT)

_PW = "guard-pass-Secure-1234"
_TOK = "guard-token-" + "x" * 40
_ENVS = ("RENDER", "VIGIL_PRODUCTION", "VIGIL_ALLOW_OPEN", "VIGIL_TRUSTED_IPS", "VIGIL_ALLOWED_ORIGINS")
_LDB = os.path.join(tempfile.mkdtemp(prefix="sec_login_"), "login_limit.db")   # never the real ledger's folder


class _Gate(object):
    """The app with a known login and token, the production switches as asked, the limiter empty; all put back."""

    def __init__(self, password=_PW, token=_TOK, **env):
        self.password, self.token, self.env = password, token, env

    def __enter__(self):
        import app as A
        self.A = A
        self.saved = (A.APP_PASSWORD, A._SIM_TOKEN, {k: os.environ.get(k) for k in _ENVS}, A._LOGIN_DB)
        A.APP_PASSWORD, A._SIM_TOKEN, A._LOGIN_DB = self.password, self.token, _LDB
        for k in _ENVS:
            os.environ.pop(k, None)
        os.environ.update({k: v for k, v in self.env.items() if v is not None})
        _clear(A)
        return A

    def __exit__(self, *a):
        A = self.A
        _clear(A)
        A.APP_PASSWORD, A._SIM_TOKEN, A._LOGIN_DB = self.saved[0], self.saved[1], self.saved[3]
        for k, v in self.saved[2].items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _clear(A):
    A._login_reset()


def _fails(A, key, blocked_key=None):
    """Rows in the shared file: a client's failures in the window, or (blocked_key) whether it is blocked now."""
    import sqlite3
    con = sqlite3.connect(A._LOGIN_DB)
    try:
        if blocked_key is not None:
            return con.execute("SELECT COUNT(*) FROM login_block WHERE k = ? AND until > ?",
                               (blocked_key, time.time())).fetchone()[0] == 1
        return con.execute("SELECT COUNT(*) FROM login_fail WHERE k = ?", (key,)).fetchone()[0]
    finally:
        con.close()


def _basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


def _routes(A):
    """Every (path, method) the app serves, with a stand-in value for each variable part."""
    out = []
    for r in A.app.url_map.iter_rules():
        path = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", lambda m: "app.js" if m.group(1) == "filename" else "1", r.rule)
        for m in sorted((r.methods or set()) - {"HEAD", "OPTIONS"}):
            out.append((path, m))
    return out


def _call(c, path, method, **kw):
    return c.open(path, method=method, **kw)


def run(ck):
    import app as A
    routes = _routes(A)
    public = set(A._PUBLIC_PATHS)
    c = A.app.test_client()

    # ---- SEC1: no credentials, every route --------------------------------------------------------------------
    with _Gate() as A:
        bad = []
        for path, m in routes:
            r = _call(c, path, m)
            want = 200 if path in public else 401
            if r.status_code != want:
                bad.append((path, m, r.status_code))
        hz = c.get("/healthz")
        rb = c.get("/robots.txt")
        n_post = sum(1 for _, m in routes if m != "GET")
        befores = [f.__name__ for f in A.app.before_request_funcs.get(None, [])]
        early = befores[:befores.index("_auth")] if "_auth" in befores else ["<no _auth>"]
        quiet = True
        for name in early:                 # every hook ahead of the gate must let a request through unanswered
            fn = next(f for f in A.app.before_request_funcs[None] if f.__name__ == name)
            with A.app.test_request_context("/api/version"):
                quiet = quiet and fn() is None
    ck("SEC1 no credentials, no data: every route the app serves (%d path-method pairs, %d of them writes, the static "
       "files and downloads included) answers 401; only /healthz (body exactly 'ok') and /robots.txt (disallow all) "
       "answer, and the hooks ahead of the gate answer nothing" % (len(routes), n_post),
       not bad and len(routes) > 150 and n_post > 40 and hz.status_code == 200 and hz.data == b"ok"
       and rb.status_code == 200 and "Disallow: /" in rb.get_data(as_text=True)
       and any(p.startswith("/static/") for p, _ in routes) and quiet
       and set(early) <= {"_slow_start", "_inflight_start"} and not A.app.blueprints
       and A._PUBLIC_PATHS == ("/healthz", "/robots.txt")
       and 'request.path in ("/healthz", "/robots.txt")' in __import__("inspect").getsource(A._auth),
       json.dumps({"bad": bad[:12], "n": len(routes), "early": early}))

    # ---- SEC2: wrong credentials ---------------------------------------------------------------------------------
    c = A.app.test_client()        # no cookie carried over from a section before
    with _Gate() as A:
        exp_sig = A._mint_remember(days=-1)
        forged = str(int(time.time()) + 86400) + "." + "0" * 64
        kinds = {
            "wrong token": {"headers": {"X-Sim-Token": "nope-" + _TOK}},
            "wrong password": {"headers": _basic(A.APP_USER, _PW + "x")},
            "wrong user": {"headers": _basic("someone", _PW)},
            "empty password": {"headers": _basic(A.APP_USER, "")},
            "bearer": {"headers": {"Authorization": "Bearer " + _PW}},
            "non-ascii token": {"headers": {"X-Sim-Token": "caf\xe9"}},
            "non-ascii cookie": {"headers": {"Cookie": "vigil_auth=9999999999.\xe9"}},
            "non-ascii password": {"headers": {"Authorization": "Basic " + base64.b64encode("kalshi:p\u00e4ss".encode()).decode()}},
        }
        bad = []
        sample = [(p, m) for p, m in routes if p not in public]
        for label, kw in kinds.items():
            for path, m in sample:
                _clear(A)
                if _call(c, path, m, **kw).status_code != 401:
                    bad.append((label, path, m))
        for label, cookie in (("forged cookie", forged), ("expired cookie", exp_sig), ("junk cookie", "x.y")):
            c2 = A.app.test_client()
            c2.set_cookie(A._REMEMBER_COOKIE, cookie)
            for path, m in sample[:80]:
                if _call(c2, path, m).status_code != 401:
                    bad.append((label, path, m))
        _clear(A)
        c3 = A.app.test_client()
        ok = c3.get("/api/version", headers=_basic(A.APP_USER, _PW))
        sc = ok.headers.get("Set-Cookie") or ""
        again = c3.get("/api/version").status_code
        tok_ok = c.get("/api/version", headers={"X-Sim-Token": _TOK}).status_code
        # _pc_auth_ok's own compare: reached only past the gate, so by a signed-in browser carrying a stray token
        pc_door = c3.get("/api/pc/ping", headers={"X-Sim-Token": "caf\xe9"}).status_code
    with _Gate(RENDER="true") as A:
        prod_sc = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW)).headers.get("Set-Cookie") or ""
    ck("SEC2 every wrong credential is refused on every route (a wrong token, password or user, an empty password, a "
       "Bearer header, a forged, expired or junk remember cookie, a non-ASCII token, cookie or password -- a 401, "
       "never a 500, on the PC's door too); the right password gets in and is remembered "
       "(HttpOnly, SameSite=Lax; Secure on a production host even when the request itself arrived as plain HTTP); "
       "the token gets in",
       not bad and ok.status_code == 200 and "vigil_auth=" in sc and "HttpOnly" in sc and "SameSite=Lax" in sc
       and again == 200 and tok_ok == 200 and "Secure" in prod_sc and "Secure" not in sc and pc_door == 403,
       json.dumps({"bad": bad[:12], "ok": ok.status_code, "again": again, "tok": tok_ok, "pc": pc_door,
                   "prod_sc": prod_sc[:120]}))

    # ---- SEC3: production fails closed ---------------------------------------------------------------------------
    c = A.app.test_client()        # no cookie carried over from a section before
    out = {}
    for label, pw, env in (("render", None, {"RENDER": "true"}),
                           ("render+allow_open", None, {"RENDER": "true", "VIGIL_ALLOW_OPEN": "1"}),
                           ("vigil_production", None, {"VIGIL_PRODUCTION": "1"}),
                           ("blank password", A._configured_password("   "), {"RENDER": "true"}),
                           ("empty password", A._configured_password(""), {"RENDER": "true"})):
        with _Gate(password=pw, **env) as A:
            codes = {}
            # one cheap route first: a gate that opened would otherwise run every view (network reads and all)
            probe = _call(c, "/api/version", "GET").status_code
            for path, m in (routes if probe == 503 else []):
                code = _call(c, path, m).status_code
                codes[code] = codes.get(code, 0) + 1
            out[label] = {"codes": codes, "probe": probe, "healthz": c.get("/healthz").status_code,
                          "token": c.get("/api/version", headers={"X-Sim-Token": _TOK}).status_code}
    with _Gate(password=None) as A:
        dev = c.get("/api/version").status_code
    n_pub = sum(1 for p, _ in routes if p in public)
    closed = all(v["codes"] == {503: len(routes) - n_pub, 200: n_pub} and v["healthz"] == 200 and v["token"] == 503
                 for v in out.values())
    ck("SEC3 production fails closed: with no password (or a blank or empty one) a Render host, or one marked "
       "VIGIL_PRODUCTION, answers 503 on every route -- VIGIL_ALLOW_OPEN and the token open nothing -- while the "
       "probes stay up; a dev box with no password is open; a password with spaces around it is kept exactly",
       closed and dev == 200 and A._configured_password(None) is None and A._configured_password(" pw ") == " pw "
       and "VIGIL_ALLOW_OPEN" not in __import__("inspect").getsource(A._open_ok).split('"""')[-1],
       json.dumps({"out": out, "dev": dev}))

    # ---- SEC4: trusted addresses ---------------------------------------------------------------------------------
    c = A.app.test_client()        # no cookie carried over from a section before
    spoof = {"X-Forwarded-For": "203.0.113.4"}
    with _Gate(VIGIL_TRUSTED_IPS="203.0.113.4,127.0.0.1") as A:
        dev_trusted = c.get("/api/version", headers=spoof).status_code
    with _Gate(RENDER="true", VIGIL_TRUSTED_IPS="203.0.113.4,127.0.0.1") as A:
        prod_trusted = (c.get("/api/version", headers=spoof).status_code, c.get("/api/version").status_code)
        st = A.app.test_client().get("/api/security/status", headers=_basic(A.APP_USER, _PW)).get_json() or {}
    ck("SEC4 no address is trusted on a production host: VIGIL_TRUSTED_IPS (which a forged X-Forwarded-For satisfies "
       "where nothing appends to it) opens a dev box that sets it and never a Render host, and the status page says "
       "it is set and ignored",
       dev_trusted == 200 and prod_trusted == (401, 401) and st.get("trusted_ips_set") is True
       and st.get("trusted_ips_honoured") is False
       and any("VIGIL_TRUSTED_IPS" in n for n in st.get("notes", [])),
       json.dumps({"dev": dev_trusted, "prod": prod_trusted, "st": st.get("notes")}))

    # ---- SEC5: cross-site requests -------------------------------------------------------------------------------
    c = A.app.test_client()        # no cookie carried over from a section before
    calls = []
    import data_sources as D
    real_import = D.import_manual
    D.import_manual = lambda *a, **k: calls.append(1) or {"ok": True}
    try:
        with _Gate() as A:
            cl = A.app.test_client()
            cl.get("/api/version", headers=_basic(A.APP_USER, _PW))        # a signed-in browser (the cookie)
            body = json.dumps({"kind": "nba.scores", "data": {}})

            def post(h, client=cl):
                return client.post("/api/data/import", data=body, headers=dict(h, **{"Content-Type": "application/json"}))
            res = {
                "xsite": post({"Sec-Fetch-Site": "cross-site"}).status_code,
                "samesite": post({"Sec-Fetch-Site": "same-site"}).status_code,
                "origin": post({"Origin": "https://evil.example"}).status_code,
                "null": post({"Origin": "null"}).status_code,
                "form": cl.post("/api/data/import", data="a=1", headers={"Origin": "https://evil.example",
                                "Content-Type": "application/x-www-form-urlencoded"}).status_code,
                "img": cl.get("/api/version", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors",
                                                       "Sec-Fetch-Dest": "image"}).status_code,
                "frame": cl.get("/", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                              "Sec-Fetch-Dest": "iframe"}).status_code,
                "nav_post": post({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                  "Sec-Fetch-Dest": "document"}).status_code,
                # a hostile page navigating the top window: never to the API (GETs there start work) nor /logout
                "nav_api": cl.get("/api/version", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                                           "Sec-Fetch-Dest": "document"}).status_code,
                "nav_logout": cl.get("/logout", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                                         "Sec-Fetch-Dest": "document"}).status_code,
                "delete": cl.delete("/api/bets/1", headers={"Origin": "https://evil.example"}).status_code,
                "put": cl.put("/api/bets/1", headers={"Origin": "https://evil.example"}).status_code,
                "origin_scheme": post({"Origin": "https://localhost"}).status_code,
                "origin_suffix": post({"Origin": "http://localhost.evil.example"}).status_code,
                "origin_path": post({"Origin": "http://evil.example/localhost"}).status_code,
                "origin_user": post({"Origin": "http://user@localhost"}).status_code,
                "origin_port": post({"Origin": "http://localhost:8080"}).status_code,
            }
            refused_calls = len(calls)
            res.update({
                "same_origin": post({"Sec-Fetch-Site": "same-origin", "Origin": "http://localhost"}).status_code,
                "own_origin": post({"Origin": "http://localhost"}).status_code,
                "no_headers": post({}).status_code,
                "link": cl.get("/", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate",
                                             "Sec-Fetch-Dest": "document"}).status_code,
                "typed": cl.get("/api/version", headers={"Sec-Fetch-Site": "none"}).status_code,
                "token": c.get("/api/version", headers={"X-Sim-Token": _TOK, "Sec-Fetch-Site": "cross-site",
                                                        "Origin": "https://evil.example"}).status_code,
                "unauth_xsite": c.post("/api/data/import", data=body, headers={"Origin": "https://evil.example"}).status_code,
            })
            os.environ["VIGIL_ALLOWED_ORIGINS"] = "vigil.example.org"
            res["allowed"] = post({"Origin": "https://vigil.example.org"}).status_code
        with _Gate(password=None) as A:
            res["dev_xsite"] = A.app.test_client().post("/api/data/import", data=body,
                                                        headers={"Origin": "https://evil.example"}).status_code
    finally:
        D.import_manual = real_import
    refused = ("xsite", "samesite", "origin", "null", "form", "img", "frame", "nav_post", "nav_api", "nav_logout",
               "delete", "put", "origin_scheme", "origin_suffix", "origin_path", "origin_user", "origin_port",
               "unauth_xsite", "dev_xsite")
    passed = ("same_origin", "own_origin", "no_headers", "allowed")
    ck("SEC5 another site's page cannot act as the owner: a POST it starts (Sec-Fetch-Site cross-site or same-site, a "
       "foreign or null Origin -- another scheme, port, a look-alike host, a host in the path, a user part -- a plain "
       "form, a DELETE or PUT, even a top-level form navigation) is refused 403 before the route runs, and so is a "
       "cross-site subresource or frame load, and a top-level navigation into the API or to /logout (Fable); the "
       "page's own requests, a typed address, a tapped link to a page "
       "and the token pass; an allowed origin passes; an open dev box refuses other sites too",
       all(res[k] == 403 for k in refused) and refused_calls == 0
       and all(res[k] not in (401, 403) for k in passed) and len(calls) == len(passed)
       and res["link"] == 200 and res["typed"] == 200 and res["token"] == 200,
       json.dumps({"res": res, "refused_calls": refused_calls, "calls": len(calls)}))

    # ---- SEC6: headers on every answer ---------------------------------------------------------------------------
    c = A.app.test_client()        # no cookie carried over from a section before
    hdr_bad = []
    with _Gate() as A:
        answers = [c.get("/healthz"), c.get("/robots.txt"), c.get("/api/version"),
                   c.get("/api/version", headers={"X-Sim-Token": _TOK}),
                   c.get("/api/version", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "cors"})]
        for _ in range(A.LOGIN_MAX_FAILS):
            c.get("/api/version", headers=_basic(A.APP_USER, "bad"))
        answers.append(c.get("/api/version", headers=_basic(A.APP_USER, "bad")))
        sec = c.get("/api/version", headers={"X-Sim-Token": _TOK}, base_url="https://vigil.example")
    with _Gate(password=None, RENDER="true") as A:
        answers.append(c.get("/api/version"))
    codes = [r.status_code for r in answers]
    for r in answers:
        h = r.headers
        if not (h.get("X-Robots-Tag") == "noindex, nofollow, noarchive" and h.get("X-Content-Type-Options") == "nosniff"
                and h.get("X-Frame-Options") == "DENY"):
            hdr_bad.append(r.status_code)
    ck("SEC6 every answer -- the probes, 200, 401, 403, 429 and 503 -- asks search engines not to index, follow or "
       "cache it (X-Robots-Tag, beside robots.txt) and carries nosniff and frame DENY; HTTPS answers carry HSTS",
       not hdr_bad and sorted(set(codes)) == [200, 401, 403, 429, 503]
       and "max-age" in (sec.headers.get("Strict-Transport-Security") or ""),
       json.dumps({"bad": hdr_bad, "codes": codes}))

    # ---- SEC7: failed logins -------------------------------------------------------------------------------------
    c = A.app.test_client()        # no cookie carried over from a section before
    notes = []
    import errlog
    real_note = errlog.note
    errlog.note = lambda code, exc=None, msg="", path=None, detail=None: notes.append((code, str(msg), str(path)))
    try:
        with _Gate() as A:
            ip = {"REMOTE_ADDR": "198.51.100.7"}
            other = {"REMOTE_ADDR": "198.51.100.8"}
            bare = [A.app.test_client().get("/api/version", environ_base=ip).status_code for _ in range(25)]
            fails = [A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, "bad%d" % i), environ_base=ip).status_code
                     for i in range(A.LOGIN_MAX_FAILS)]
            blk = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW), environ_base=ip)
            elsewhere = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW), environ_base=other).status_code
            ck_cookie = A.app.test_client()
            ck_cookie.set_cookie(A._REMEMBER_COOKIE, A._mint_remember())
            cookie_in = ck_cookie.get("/api/version", environ_base=ip).status_code
            tok_in = A.app.test_client().get("/api/version", headers={"X-Sim-Token": _TOK}, environ_base=ip).status_code
            # the doubling, on the limiter's own clock
            t0 = time.time() + 10_000
            for i in range(A.LOGIN_MAX_FAILS):
                A._login_failed("192.0.2.1", now=t0)
            w1 = A._login_blocked("192.0.2.1", now=t0)
            for i in range(A.LOGIN_MAX_FAILS):
                A._login_failed("192.0.2.1", now=t0 + w1 + 1)
            w2 = A._login_blocked("192.0.2.1", now=t0 + w1 + 1)
            for i in range(A.LOGIN_MAX_FAILS):
                A._login_failed("192.0.2.1", now=t0 + w1 + 1 + w2 + 1 + A.LOGIN_BLOCK_MAX_S + 5)
            w3 = A._login_blocked("192.0.2.1", now=t0 + w1 + 1 + w2 + 1 + A.LOGIN_BLOCK_MAX_S + 5)
            _clear(A)
            # a success clears the count
            for i in range(A.LOGIN_MAX_FAILS - 1):
                A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, "bad"), environ_base=other)
            A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW), environ_base=other)
            after_ok = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, "bad"), environ_base=other).status_code
            cleared = _fails(A, "198.51.100.8")
            _clear(A)
            # every address together
            for i in range(A.LOGIN_GLOBAL_FAILS):
                A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, "bad"), environ_base={"REMOTE_ADDR": "10.9.%d.%d" % (i // 200, i % 200)})
            glob = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW), environ_base={"REMOTE_ADDR": "10.99.0.1"}).status_code
            _clear(A)
            # the global tier can be switched off (VIGIL_LOGIN_GLOBAL_FAILS=0)
            saved_g = A.LOGIN_GLOBAL_FAILS
            A.LOGIN_GLOBAL_FAILS = 0
            try:
                for i in range(saved_g + 1):
                    A._login_failed("10.8.%d.%d" % (i // 200, i % 200))
                glob_off = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW), environ_base={"REMOTE_ADDR": "10.99.0.2"}).status_code
            finally:
                A.LOGIN_GLOBAL_FAILS = saved_g
            _clear(A)
            # bounded (the cap made small so the check is quick)
            saved_k = A.LOGIN_KEYS_MAX
            A.LOGIN_KEYS_MAX = 50
            try:
                for i in range(120):
                    A._login_failed("10.7.%d.%d" % (i // 200, i % 200), now=t0 - 50_000 + i)
                size = A._login_counts(now=t0 - 50_000 + 200)[0]
            finally:
                A.LOGIN_KEYS_MAX = saved_k
            _clear(A)
            # kept in the shared file: a recycled worker (its memory and its table check gone) still sees the block
            for i in range(A.LOGIN_MAX_FAILS):
                A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, "bad"), environ_base=ip)
            with A._login_lock:
                A._login_state.clear()
            A._login_db_ready[0] = None
            survives = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW), environ_base=ip).status_code
            in_file = _fails(A, None, blocked_key="198.51.100.7")
            _clear(A)
            # the client is Cloudflare's CF-Connecting-IP where present: one client behind many proxy addresses is one
            # client, and two clients behind one proxy address are two
            for i in range(A.LOGIN_MAX_FAILS):
                A.app.test_client().get("/api/version", headers=dict(_basic(A.APP_USER, "bad"), **{"CF-Connecting-IP": "198.51.100.50"}),
                                        environ_base={"REMOTE_ADDR": "172.16.0.%d" % (i + 1)})
            cf_same = A.app.test_client().get("/api/version", headers=dict(_basic(A.APP_USER, _PW), **{"CF-Connecting-IP": "198.51.100.50"}),
                                              environ_base={"REMOTE_ADDR": "172.16.0.99"}).status_code
            cf_other = A.app.test_client().get("/api/version", headers=dict(_basic(A.APP_USER, _PW), **{"CF-Connecting-IP": "198.51.100.51"}),
                                               environ_base={"REMOTE_ADDR": "172.16.0.1"}).status_code
            with A.app.test_request_context("/api/version", headers={"CF-Connecting-IP": "x; drop table"},
                                            environ_base={"REMOTE_ADDR": "192.0.2.9"}):
                cf_junk = A._login_client()
            _clear(A)
            # the shared file unusable: this worker's memory carries the count, ledgered
            saved_db = A._LOGIN_DB
            A._LOGIN_DB, A._login_db_ready[0] = "/nonexistent-vigil-dir/login_limit.db", None
            try:
                for i in range(A.LOGIN_MAX_FAILS):
                    A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, "bad"), environ_base=other)
                mem_blk = A.app.test_client().get("/api/version", headers=_basic(A.APP_USER, _PW), environ_base=other).status_code
            finally:
                A._LOGIN_DB, A._login_db_ready[0] = saved_db, None
            _clear(A)
            # a burst: 40 wrong passwords at once from one client -- exactly LOGIN_MAX_FAILS get an answer, the rest wait
            import threading
            burst, gate = [], threading.Barrier(40)

            def _hit():
                cl_b = A.app.test_client()
                gate.wait()
                burst.append(cl_b.get("/api/version", headers=_basic(A.APP_USER, "bad"),
                                      environ_base={"REMOTE_ADDR": "198.51.100.77"}).status_code)
            ths = [threading.Thread(target=_hit) for _ in range(40)]
            for th in ths:
                th.start()
            for th in ths:
                th.join(60)
            _clear(A)
            # a wrong token's ledger row names the route, never the sender's path
            A.app.test_client().get("/attacker-text-0-<b>", headers={"X-Sim-Token": "x"})
    finally:
        errlog.note = real_note
    leaks = [n for n in notes if n[0].startswith("SEC-login") and re.search(r"\d+\.\d+\.\d+\.\d+", n[1] + n[2])]
    bad_tok = [n for n in notes if n[0] == "SEC-bad-token"]
    tok_leak = [n for n in bad_tok if "attacker" in n[1] + n[2]]
    ck("SEC7 failed logins are limited: a visit with no credentials is no failure; 10 wrong passwords from an address "
       "block it -- the right password too -- 429 with Retry-After, the block doubling (60 s, 120 s) and starting "
       "over after an hour quiet; another address, the remember cookie and the token still get in from it; a "
       "success clears the count; 60 failures across every address block all password attempts (a tier that can be "
       "switched off); a burst of 40 at once gets exactly 10 answers (checked and counted in one step); the counts "
       "are in a file every worker shares and outlive a recycled worker; the client is "
       "Cloudflare's CF-Connecting-IP when it is an address; an unusable file falls back to memory, ledgered; the "
       "ledger names no address and no path a sender chose; the table stays bounded",
       all(b == 401 for b in bare) and all(f == 401 for f in fails) and blk.status_code == 429
       and int(blk.headers.get("Retry-After") or 0) > 0 and elsewhere == 200 and cookie_in == 200 and tok_in == 200
       and w1 == A.LOGIN_BLOCK_S and w2 == 2 * A.LOGIN_BLOCK_S and w3 == A.LOGIN_BLOCK_S
       and after_ok == 401 and cleared == 1 and glob == 429 and glob_off == 200 and 0 < size <= 50 and not leaks
       and survives == 429 and in_file and cf_same == 429 and cf_other == 200 and cf_junk == "192.0.2.9"
       and mem_blk == 429 and any(n[0] == "SEC-limit-db" for n in notes) and bad_tok and not tok_leak
       and burst.count(401) == A.LOGIN_MAX_FAILS and burst.count(429) == 40 - A.LOGIN_MAX_FAILS
       and any(n[0] == "SEC-login-block" for n in notes) and any(n[0] == "SEC-login-global" for n in notes),
       json.dumps({"bare": sorted(set(bare)), "fails": sorted(set(fails)), "blk": blk.status_code, "elsewhere": elsewhere,
                   "cookie": cookie_in, "tok": tok_in, "w": [w1, w2, w3], "after_ok": after_ok, "cleared": cleared,
                   "glob": glob, "glob_off": glob_off, "size": size, "survives": survives, "in_file": in_file,
                   "cf": [cf_same, cf_other, cf_junk], "mem": mem_blk, "burst": [burst.count(401), burst.count(429)], "bad_tok": bad_tok, "tok_leak": tok_leak,
                   "leaks": leaks[:3]}))

    # ---- SEC8: owner-only answers and what the token may read ----------------------------------------------------
    c = A.app.test_client()        # no cookie carried over from a section before
    with _Gate(RENDER="true") as A:
        tok_h = {"X-Sim-Token": _TOK}
        owner = {"status": c.get("/api/security/status", headers=tok_h).status_code,
                 "contest": c.get("/api/nba/contest", headers=tok_h).status_code,
                 "import": c.post("/api/data/import", json={}, headers=tok_h).status_code,
                 "budget": c.get("/api/budget", headers=tok_h).status_code}
        mine = A.app.test_client().get("/api/security/status", headers=_basic(A.APP_USER, _PW))
        prox = {"X-Forwarded-For": "203.0.113.9, 10.1.2.3", "CF-Connecting-IP": "203.0.113.9"}
        full = c.get("/api/version/full", headers=dict(tok_h, **prox))
        text = mine.get_data(as_text=True) + full.get_data(as_text=True)
        js = mine.get_json() or {}
        fj = full.get_json() or {}
    want_keys = {"production", "login_configured", "password_at_least_12", "secret_key_set", "token_configured",
                 "token_at_least_32", "token_differs_from_password", "trusted_ips_set", "trusted_ips_honoured",
                 "open_override_set", "open_override_honoured", "remember_days", "secure_cookie", "login_limit",
                 "limiter_store", "proxy", "notes"}

    def _leaves(v):
        if isinstance(v, dict):
            for x in v.values():
                yield from _leaves(x)
        elif isinstance(v, list):
            for x in v:
                yield from _leaves(x)
        else:
            yield v
    leaves = list(_leaves(js))
    clauses = {
        "token refused on owner routes": all(v == 403 for v in owner.values()),
        "answers": mine.status_code == 200 and full.status_code == 200,
        "no secret or address in either": _PW not in text and _TOK not in text and "203.0.113" not in text
        and "10.1.2.3" not in text,
        "status keys exactly": set(js) == want_keys,
        "status values bool/int/None or a fixed note": all(isinstance(x, (bool, int, type(None))) or
                                                           (isinstance(x, str) and len(x) < 120) for x in leaves),
        "no figure equal to a secret's length": not any(type(x) is int and x in (len(_PW), len(_TOK)) for x in leaves),
        "status facts": js.get("login_configured") is True and js.get("production") is True
        and js.get("open_override_honoured") is False and js.get("limiter_store") in ("shared file", "this worker's memory"),
        "version proxy block": isinstance(fj.get("proxy"), dict) and fj["proxy"].get("xff_entries") == 2
        and fj["proxy"].get("cf_connecting_ip") is True,
        "version security block yes/no only": set(fj.get("security") or {}) == {"production", "login_configured",
                                                                                "trusted_ips_honoured"}
        and all(isinstance(v, bool) for v in (fj.get("security") or {}).values()),
    }
    ck("SEC8 the owner's answers refuse the automation token on its presence (the security status, the contest center, "
       "his manual entries, his budget); the security status (a fixed set of keys, yes/no and counts) and the version "
       "answer (which a workflow publishes) never carry the password, the token, a secret's length or an address",
       all(clauses.values()),
       json.dumps({"failed": [k for k, v in clauses.items() if not v], "owner": owner, "keys": sorted(js),
                   "proxy": fj.get("proxy")}))

    # ---- SEC10: the proxy settings the address rules assume, and where the counts live -------------------------
    from werkzeug.middleware.proxy_fix import ProxyFix
    import errlog as _el
    wa = A.app.wsgi_app
    pf = isinstance(wa, ProxyFix) and (wa.x_for, wa.x_proto, wa.x_host, wa.x_port, wa.x_prefix) == (1, 1, 1, 0, 0)
    beside = (os.path.dirname(os.path.abspath(A._LOGIN_DB)) if not os.environ.get("VIGIL_LOGIN_DB")
              else os.path.dirname(os.path.abspath(_el._DB)))
    ck("SEC10 ProxyFix trusts exactly one hop for the address, scheme and host (a second X-Forwarded-For hop would "
       "let any client name its own address); the failed-login counts live in a .db file beside the ledger (git "
       "ignores *.db); the API and /logout are never a page another site may navigate to",
       pf and beside == os.path.dirname(os.path.abspath(_el._DB)) and str(A._LOGIN_DB).endswith(".db")
       and not A._page_path("/api/version") and not A._page_path("/logout") and not A._page_path("/api")
       and A._page_path("/") and A._page_path("/static/app.js"),
       json.dumps({"proxyfix": [getattr(wa, k, None) for k in ("x_for", "x_proto", "x_host", "x_port", "x_prefix")],
                   "db": str(A._LOGIN_DB)}))

    # ---- SEC9: nothing private tracked ---------------------------------------------------------------------------
    try:
        files = subprocess.run(["git", "ls-files"], cwd=_ROOT, capture_output=True, text=True, timeout=60).stdout.split("\n")
    except (OSError, subprocess.SubprocessError) as e:
        files = None
        ck("SEC9 git can list the tracked files", False, repr(e))
    if files is not None:
        private = re.compile(r"(^|/)(vigil-pc\.cfg|vigil_budget\.json|ai_jobs\.json|ai_status\.json|notify_state\.json|"
                             r"calib_params\.json|\.env)$|\.(db|sqlite3|db-wal|db-shm)$|^(pc-simcache|pc-deepcache)/|"
                             r"^pc-standings(-nba)?/(?!README\.txt$)|contest-standings-")
        tracked = [f for f in files if f and private.search(f)]
        ignored = subprocess.run(["git", "check-ignore", "vigil-pc.cfg", "vigil_budget.json", "ai_jobs.json", ".env",
                                  "x.db", "pc-simcache/a", "pc-deepcache/a", "pc-standings/a.zip",
                                  "pc-standings-nba/a.csv", "calib_params.json"],
                                 cwd=_ROOT, capture_output=True, text=True, timeout=60).stdout.split()
        # credential shapes, written split so this file never matches itself
        shapes = "|".join(["gh" + "p_[A-Za-z0-9]{30,}", "github" + "_pat_[A-Za-z0-9_]{30,}", "sk-" + "ant-[A-Za-z0-9-]{20,}",
                           "AK" + "IA[0-9A-Z]{16}", "-----BEGIN [A-Z ]*PRIV" + "ATE KEY-----", "xox" + "[bap]-[0-9A-Za-z-]{20,}"])
        g = subprocess.run(["git", "grep", "-I", "-l", "-E", shapes], cwd=_ROOT, capture_output=True, text=True, timeout=120)
        hits = [f for f in g.stdout.split("\n") if f]
        ck("SEC9 nothing private is tracked: the PC's config and caches, the owner's budget and AI questions, the "
           "databases, .env and standings exports are all ignored by git and none is in the tree; no tracked file "
           "holds a GitHub, Anthropic, AWS or Slack credential or a private key",
           not tracked and len(ignored) == 10 and not hits and len(files) > 500,
           json.dumps({"tracked": tracked[:10], "ignored": ignored, "hits": hits[:10]}))


if __name__ == "__main__":
    PASS, FAIL = [], []

    def ck(name, cond, detail=""):
        (PASS if cond else FAIL).append((name, detail))
        print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"   {detail}"))
    run(ck)
    print(f"{len(PASS)} passed, {len(FAIL)} failed")
    sys.exit(1 if FAIL else 0)
