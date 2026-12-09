"""Azure App Service runtime: existing generated pages + same-origin API."""
import os
import json
import hmac
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path
from flask import Flask, request, jsonify, abort, redirect, send_from_directory, Response
from itsdangerous import URLSafeTimedSerializer, BadSignature
from crud import execute, authorize_station, GameError
from storage import serve_blob
# The generated HTML and Flask API run on the same website.
app = Flask(__name__, static_folder=None)
app.config['MAX_CONTENT_LENGTH'] = 128 * 1024
SITE = Path(__file__).resolve().parent / 'site'
# The manifest lists valid games, stations and survey questions.
MANIFEST = json.loads((SITE / 'manifest.json').read_text(encoding='utf-8'))
RELEASE = (SITE / 'release.txt').read_text().strip()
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

# Only the organizer may open the dashboard or manage teams.
def require_host():
    auth = request.authorization
    if not auth or auth.type != 'basic' or auth.username != 'host' or (not hmac.compare_digest((auth.password or '').encode(), HOST_PASSWORD.encode())):
        abort(Response('Host login required.', 401, {'WWW-Authenticate': 'Basic realm="Game Publisher", charset="UTF-8"'}))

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
        lines.extend(['', f"Team: {teams.get(r['teamId'], r['teamId'])}", r['stationTitle'], r['question'], f"{r['answer']} {r['answerLabel']}", r['suggestion']])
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

# Health check for the web process (not a database connectivity test).
@app.get('/health')
def health():
    return jsonify(ok=True)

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
    response.set_cookie('station_access', SIGNER.dumps([game, station, *values]), max_age=12 * 3600, secure=True, httponly=True, samesite='Lax', path=f'/stations/{game}/{station}/')
    return response

# Check the signed cookie before retrieving a private image or video.
@app.get('/stations/<game>/<station>/<path:path>')
def station_assets(game, station, path):
    if station not in MANIFEST.get(game, {}) or path.endswith('.html') or any((p in ('', '.', '..') for p in path.split('/'))):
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
