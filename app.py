"""Azure App Service runtime: existing generated pages + same-origin API."""
import os
import json
import hmac
import smtplib
import ssl
import time
import logging
from email.message import EmailMessage
from pathlib import Path
from flask import Flask, request, jsonify, abort, redirect, send_from_directory, Response, g
from itsdangerous import URLSafeTimedSerializer, BadSignature
from crud import execute, authorize_station, GameError
from storage import serve_blob
from db import transaction
# The browser receives HTML from Flask and sends dashboard actions as JSON.
# Flask checks access before sending private pages or media.
# The generated HTML and Flask API run on the same website.
class SafeFlask(Flask):
    # Never include request paths, database exception text or credentials in logs.
    def log_exception(self, exc_info):
        self.logger.error('Unhandled application error')

app = SafeFlask(__name__, static_folder=None)
app.logger.setLevel(logging.INFO)
# Explicit metrics only, not automatic HTTP tracing (station links contain tokens).
# Initialize once in each Gunicorn worker; do not use --preload.
request_count = request_time = None
if os.getenv('APPLICATIONINSIGHTS_CONNECTION_STRING'):
    try:
        from azure.monitor.opentelemetry.exporter import AzureMonitorMetricExporter
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        exporter = AzureMonitorMetricExporter()
        reader = PeriodicExportingMetricReader(exporter, export_interval_millis=60000)
        meter_provider = MeterProvider(metric_readers=[reader])
        meter = meter_provider.get_meter('game-publisher')
        request_count = meter.create_counter('game.requests', unit='1')
        request_time = meter.create_histogram('game.request.duration', unit='ms')
    except Exception:
        app.logger.warning('Application metrics initialization failed')

@app.before_request
def start_timer():
    g.request_started = time.perf_counter()

@app.after_request
def collect_metrics(response):
    # Only fixed route templates and status classes, never URLs or survey data.
    route = request.url_rule.rule if request.url_rule else 'unmatched'
    status = str(response.status_code // 100) + 'xx'
    if request_count is not None and request_time is not None:
        try:
            attributes = {'route': route, 'status': status}
            request_count.add(1, attributes)
            request_time.record((time.perf_counter() - g.request_started) * 1000, attributes)
        except Exception:
            pass  # Monitoring must not interrupt a game.
    if response.status_code >= 500:
        app.logger.warning('Request failed: route=%s status=%s', route, status)
    return response
app.config['MAX_CONTENT_LENGTH'] = 128 * 1024
SITE = Path(__file__).resolve().parent / 'site'
# The manifest lists valid games, stations and survey questions.
MANIFEST = json.loads((SITE / 'manifest.json').read_text(encoding='utf-8'))
RELEASE = (SITE / 'release.txt').read_text().strip()
# A signed cookie lets a player request the assets of an assigned station.
# The signature detects changes to the cookie; it does not encrypt the contents.
# Sign station cookies so that a player cannot change their access details.
SIGNER = URLSafeTimedSerializer(os.environ['APP_SECRET'], salt='station-cookie-v1')
HOST_PASSWORD = os.environ['HOST_PASSWORD']
if len(HOST_PASSWORD) < 16 or len(os.environ['APP_SECRET']) < 32:
    raise RuntimeError('Set strong HOST_PASSWORD and APP_SECRET.')

# Basic browser security headers for all responses.
@app.after_request
def safety_headers(response):
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Cache-Control'] = 'private, no-store'
    return response

# The host password is configured during deployment, not stored in this file.
# HTTPS protects the Basic authentication header in transit.
# Only the organizer may open the dashboard or manage teams.
def require_host():
    auth = request.authorization
    if (
        not auth
        or auth.type != 'basic'
        or auth.username != 'host'
        or (not hmac.compare_digest(
            (auth.password or '').encode(),
            HOST_PASSWORD.encode(),
        ))
    ):
        abort(Response(
            'Host login required.',
            401,
            {'WWW-Authenticate': 'Basic realm="Game Publisher", charset="UTF-8"'},
        ))

# Optional: send the survey report through a configured email provider.
def mail_summary(game, sid, data):
    names = ('SMTP_HOST', 'SMTP_USER', 'SMTP_PASSWORD', 'SMTP_FROM', 'SUMMARY_TO')
    if not all((os.getenv(n) for n in names)):
        raise GameError('Email is not configured. Contact the administrator.', 503)
    msg = EmailMessage()
    msg['Subject'] = f'Game survey summary: {game}'
    msg['From'] = os.environ['SMTP_FROM']
    msg['To'] = os.environ['SUMMARY_TO']
    teams = {t['id']: t['name'] + (' (Archived)' if t.get('archived') else '') for t in data['teams']}
    lines = [f'Session: {sid}']
    for r in data['responses']:
        lines.extend([
            '',
            f"Team: {teams.get(r['teamId'], r['teamId'])}",
            r['stationTitle'],
            r['question'],
            f"{r['answer']} {r['answerLabel']}",
            r['suggestion'],
        ])
    msg.set_content('\n'.join(lines))
    try:
        with smtplib.SMTP(os.environ['SMTP_HOST'], int(os.getenv('SMTP_PORT', '587')), timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(os.environ['SMTP_USER'], os.environ['SMTP_PASSWORD'])
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException):
        app.logger.warning('Email delivery failed')
        raise GameError('Email delivery failed.', 502)

# Main API endpoint: the dashboard and station pages send JSON here.
@app.post('/api/game')
def api():
    if not request.is_json:
        return (jsonify(ok=False, error='JSON required.'), 415)
    d = request.get_json(silent=True)
    if not isinstance(d, dict):
        return (jsonify(ok=False, error='Invalid request.'), 400)
    # Team completion uses a team token; all management actions require host login.
    if d.get('action') != 'done' or 'hostToken' in d:
        require_host()
    try:
        data = execute(d, MANIFEST)
        if d.get('action') == 'emailSummary':
            mail_summary(d['gameSlug'], d['sessionId'], data)
            data = {}
        return jsonify(ok=True, **data)
    except GameError as e:
        return (jsonify(ok=False, error=str(e)), e.status)
    except Exception:
        # Do not expose database errors or access tokens to visitors.
        app.logger.error('Runtime operation failed')
        return (jsonify(ok=False, error='Service temporarily unavailable.'), 503)

# Readiness: verify Flask and its SQL identity/network connection.
# Do not disclose database errors or perform writes during a health check.
@app.get('/health')
def health():
    try:
        with transaction() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        return jsonify(ok=True)
    except Exception:
        return jsonify(ok=False), 503

@app.get('/')
def root():
    return redirect('/host/')

# Protect the host dashboard and its setup pages.
@app.get('/host/')
@app.get('/host/<path:path>')
def host_pages(path='index.html'):
    require_host()
    if path.endswith('/'):
        path += 'index.html'
    if not path.endswith('.html'):
        abort(404)
    return send_from_directory(SITE / 'host', path)

# A team can open only the station currently assigned to it.
@app.get('/stations/<game>/<station>/')
@app.get('/stations/<game>/<station>/index.html')
def station_page(game, station):
    if station not in MANIFEST.get(game, {}):
        abort(404)
    values = [request.args.get(k, '') for k in ('session', 'team', 'key')]
    if not authorize_station(game, station, *values):
        abort(403)
    response = send_from_directory(SITE / 'stations' / game / station, 'index.html')
    response.set_cookie(
        'station_access',
        SIGNER.dumps([game, station, *values]),
        max_age=12 * 3600,
        secure=True,
        httponly=True,
        samesite='Lax',
        path=f'/stations/{game}/{station}/',
    )
    return response

# Check the signed cookie before retrieving a private image or video.
@app.get('/stations/<game>/<station>/<path:path>')
def station_assets(game, station, path):
    if (
        station not in MANIFEST.get(game, {})
        or path.endswith('.html')
        or any((p in ('', '.', '..') for p in path.split('/')))
    ):
        abort(404)
    try:
        values = SIGNER.loads(request.cookies.get('station_access', ''), max_age=12 * 3600)
    except BadSignature:
        abort(403)
    if values[:2] != [game, station] or not authorize_station(game, station, *values[2:]):
        abort(403)
    return serve_blob(f'stations/{game}/{station}/{path}', RELEASE)

# Shared CSS and JavaScript are public; full game previews require host login.
@app.get('/<path:path>')
def common_assets(path):
    if path in ('site.css', 'unlock.js', 'menu.js', 'slideshow.js'):
        return serve_blob(path, RELEASE)
    parts = path.split('/')
    if len(parts) >= 2 and parts[0] in MANIFEST and (not any((p in ('', '.', '..') for p in parts))):
        require_host()
        if path.endswith('.html'):
            return send_from_directory(SITE, path)
        return serve_blob(path, RELEASE)
    abort(404)
