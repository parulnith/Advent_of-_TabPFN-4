"""Prior Labs OAuth with PKCE for loopback and protected Vercel sessions."""

from pathlib import Path
import base64, hashlib, logging, os, secrets, time
from urllib.parse import urlencode
from flask import redirect, request, session, Response, has_request_context
import requests

SERVER = "https://api.priorlabs.ai/mcp/server"
BASE = "https://api.priorlabs.ai/mcp/"
REDIRECT = "http://127.0.0.1:5057/oauth/callback"
CLOUD=os.getenv('VERCEL')=='1' or Path('hosted-release').exists()

TOKEN = Path(".deps/mcp-session")


def token():
    if CLOUD:
        return session.get("prior") if has_request_context() else None
    return TOKEN.read_text().strip() if TOKEN.exists() else None


def protect(app):
    password=os.getenv("METERLENS_PASSWORD","")
    signing=hashlib.sha256((os.environ.get("GEMINI_API_KEY","")+":"+password).encode()).digest()
    app.config.update(SECRET_KEY=signing,SESSION_COOKIE_NAME="__Host-meterlens",
                      SESSION_COOKIE_SECURE=True,SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax",TRUSTED_HOSTS=[h for h in
                      (os.getenv("VERCEL_PROJECT_PRODUCTION_URL"),os.getenv("VERCEL_URL"),
                       "meterlens-discom.vercel.app") if h])
    @app.before_request
    def require_login():
        # A deployment can opt into temporary public access. Default to private.
        if (request.host == "meterlens-discom.vercel.app"
                and os.getenv("METERLENS_PUBLIC_DEMO") == "1"
                and time.time() < 1801436400):  # 1 February 2027, midnight CET
            return
        auth=request.authorization
        if not password or not auth or auth.type!="basic" or auth.username!="meterlens" or not secrets.compare_digest((auth.password or "").encode(),password.encode()):
            return Response("Sign in to MeterLens",401,{"WWW-Authenticate":'Basic realm="MeterLens"'})

    @app.after_request
    def private(response):
        response.headers.update({"Cache-Control":"private, no-store","Referrer-Policy":"no-referrer","X-Frame-Options":"DENY"})
        return response


def install(app):
    logging.getLogger("werkzeug").setLevel(logging.ERROR)

    @app.get("/connect")
    def connect():
        uri="https://"+request.host+"/oauth/callback" if CLOUD else REDIRECT
        client=session.get("client")
        if not client:
            response = requests.post(
                BASE + "register",
                json={
                    "client_name": "MeterLens",
                    "redirect_uris": [uri],
                    "grant_types": ["authorization_code"],
                    "response_types": ["code"],
                    "token_endpoint_auth_method": "none",
                },
                timeout=20,
            )
            if not response.ok:
                return "Prior Labs registration failed. HTTP " + str(
                    response.status_code
                ), 502
            client = response.json()["client_id"]
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(56)
        challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
            .rstrip(b"=")
            .decode()
        )
        session.update(client=client, verifier=verifier, started=time.time(), state=state, uri=uri)
        args = dict(
            client_id=client,
            redirect_uri=uri,
            response_type="code",
            scope="mcp:access",
            resource=SERVER,
            state=state,
            code_challenge=challenge,
            code_challenge_method="S256",
        )
        res = redirect(BASE + "authorize?" + urlencode(args))

        return res

    @app.get("/oauth/callback")
    def callback():
        state = request.args.get("state", "")
        if not state or session.pop("state",None)!=state:
            return 'Sign-in state expired. <a href="/connect">Try again</a>', 400
        verifier, started = session.pop("verifier"),session.pop("started")
        client,uri=session["client"],session["uri"]
        code = request.args.get("code")
        if not code or time.time() - started > 900:
            return 'Sign-in incomplete. <a href="/connect">Try again</a>', 400
        r = requests.post(
            BASE + "token",
            data=dict(
                grant_type="authorization_code",
                client_id=client,
                code=code,
                redirect_uri=uri,
                code_verifier=verifier,
                resource=SERVER,
            ),
            timeout=25,
        )
        if not r.ok:
            return (
                'Prior Labs token exchange failed. <a href="/connect">Try again</a>',
                502,
            )
        if CLOUD:
            session.clear()
            session["prior"]=r.json()["access_token"]
            return redirect("/")
        with os.fdopen(
            os.open(
                TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600
            ),
            "w",
        ) as handle:
            handle.write(r.json()["access_token"])
        res = redirect("/")
        session.clear()
        res.headers["Referrer-Policy"] = "no-referrer"
        return res
