"""SQL operations using the original dashboard action names and JSON contract."""
import hashlib
import hmac
import re
from db import transaction

# CRUD means Create, Read, Update and Delete. This application archives
# teams rather than deleting them so their survey history is preserved.
# SQL statements use ? placeholders so user input stays separate from SQL code.
# Return a simple error message and HTTP status to the browser.
class GameError(Exception):

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status

# Reject missing, empty or excessively long input.
def required_text(data, name, limit=80):
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise GameError(f'Invalid {name}.')
    return value

# Restrict IDs to characters that are safe in links.
def valid_id(data, name, limit=80):
    value = required_text(data, name, limit)
    if not re.fullmatch('[a-zA-Z0-9_-]+', value):
        raise GameError(f'Invalid {name}.')
    return value

# The database needs to verify tokens, but does not need the original values.
# Store a hash of each access token rather than the original token.
def hash_token(data, name):
    value = required_text(data, name, 200)
    if len(value) < 24:
        raise GameError('Invalid access token.', 403)
    return hashlib.sha256(value.encode()).digest()

# Use a timing-resistant comparison when checking secret token hashes.
# Compare the supplied token hash with the stored hash.
def tokens_match(stored, supplied):
    return hmac.compare_digest(bytes(stored), supplied)

# Lock the session row during changes to prevent conflicting team updates.
def get_session(cursor, session_id, game, lock=True):
    hint = ' WITH (UPDLOCK,HOLDLOCK)' if lock else ''
    return cursor.execute(
        f'SELECT host_hash,ended_at,game_slug FROM dbo.game_sessions{hint} WHERE session_id=?',
        session_id,
    ).fetchone()

# Verify that the host owns this session.
def check_host(cursor, data, session_id, game, allow_ended=False):
    row = get_session(cursor, session_id, game)
    if not row or row.game_slug != game or (not tokens_match(row.host_hash, hash_token(data, 'hostToken'))):
        raise GameError('Invalid host session.', 403)
    if row.ended_at and (not allow_ended):
        raise GameError('Session ended.', 409)
    return row

# Find the team within the current session.
def get_team(cursor, session_id, team_id):
    row = cursor.execute(
        'SELECT token_hash, archived FROM dbo.teams WHERE session_id=? AND team_id=?',
        session_id,
        team_id,
    ).fetchone()
    if not row:
        raise GameError('Unknown team.', 404)
    return row

# Build the progress and survey data displayed in the dashboard.
def read_session(cursor, session_id, include_archived=False):
    rows = cursor.execute(
        'SELECT team_id,team_name,archived FROM dbo.teams WHERE session_id=? AND (archived=0 OR ?=1) ORDER BY created_at,team_id',
        session_id,
        int(include_archived),
    ).fetchall()
    teams = []
    for team_row in rows:
        stations = cursor.execute(
            'SELECT station_id,status FROM dbo.team_stations WHERE session_id=? AND team_id=? ORDER BY sequence_no',
            session_id,
            team_row.team_id,
        ).fetchall()
        teams.append(dict(
            id=team_row.team_id,
            name=team_row.team_name,
            archived=bool(team_row.archived),
            flow=[s.station_id for s in stations],
            completed=[s.station_id for s in stations if s.status == 'completed'],
            current=next((s.station_id for s in stations if s.status == 'assigned'), None),
        ))
    responses = cursor.execute(
        'SELECT team_id,station_id,station_title,question,answer,answer_label,suggestion FROM dbo.responses r WHERE r.session_id=? AND EXISTS (SELECT 1 FROM dbo.teams t WHERE t.session_id=r.session_id AND t.team_id=r.team_id AND (t.archived=0 OR ?=1)) ORDER BY created_at',
        session_id,
        int(include_archived),
    ).fetchall()
    return dict(
        teams=teams,
        responses=[
            dict(
                teamId=r.team_id,
                stationId=r.station_id,
                stationTitle=r.station_title,
                question=r.question,
                answer=r.answer,
                answerLabel=r.answer_label,
                suggestion=r.suggestion,
            )
            for r in responses
        ],
    )

# Create a session if needed, then save the team and its station order.
def register(cursor, data, session_id, game, stations):
    team_id = valid_id(data, 'teamId')
    name = required_text(data, 'teamName', 60).strip()
    host_hash = hash_token(data, 'hostToken')
    token_hash = hash_token(data, 'token')
    flow = data.get('flow')
    if (
        not isinstance(flow, list)
        or not flow
        or len(flow) > 500
        or any((not isinstance(x, str) or x not in stations for x in flow))
        or (len(set(flow)) != len(flow))
    ):
        raise GameError('Invalid station flow.')
    row = get_session(cursor, session_id, game)
    if row:
        if row.game_slug != game or not tokens_match(row.host_hash, host_hash) or row.ended_at:
            raise GameError('Invalid or ended host session.', 403)
    else:
        cursor.execute(
            'INSERT dbo.game_sessions(session_id,game_slug,host_hash) VALUES (?,?,?)',
            session_id,
            game,
            host_hash,
        )
    existing = cursor.execute(
        'SELECT token_hash,team_name,archived FROM dbo.teams WHERE session_id=? AND team_id=?',
        session_id,
        team_id,
    ).fetchone()
    if existing:
        if existing.archived:
            raise GameError('Team is archived.', 409)
        saved = [r.station_id for r in cursor.execute(
            'SELECT station_id FROM dbo.team_stations WHERE session_id=? AND team_id=? ORDER BY sequence_no',
            session_id,
            team_id,
        ).fetchall()]
        if tokens_match(existing.token_hash, token_hash) and existing.team_name == name and (saved == flow):
            return
        raise GameError('Team ID already exists.', 409)
    if cursor.execute('SELECT 1 FROM dbo.teams WHERE session_id=? AND team_name=?', session_id, name).fetchone():
        raise GameError('Team name already exists.', 409)
    cursor.execute(
        'INSERT dbo.teams(session_id,team_id,team_name,token_hash) VALUES (?,?,?,?)',
        session_id,
        team_id,
        name,
        token_hash,
    )
    for i, station in enumerate(flow):
        cursor.execute(
            'INSERT dbo.team_stations(session_id,team_id,station_id,sequence_no) VALUES (?,?,?,?)',
            session_id,
            team_id,
            station,
            i,
        )

# Find the first station that the team has not completed.
def next_station(cursor, session_id, team_id):
    return cursor.execute(
        "SELECT TOP (1) station_id,status FROM dbo.team_stations WHERE session_id=? AND team_id=? AND status<>'completed' ORDER BY sequence_no",
        session_id,
        team_id,
    ).fetchone()

# Validate feedback against the survey defined in the game manifest.
def response_values(data, definition):
    survey = definition.get('survey') or {}
    question = survey.get('question', '')
    prompt = survey.get('suggestion', '')
    answer = data.get('answer', '')
    label = ''
    suggestion = data.get('suggestion', '')
    if (
        not isinstance(answer, str)
        or not isinstance(suggestion, str)
        or len(answer) > 100
        or (len(suggestion) > 10000)
    ):
        raise GameError('Invalid feedback.')
    suggestion = suggestion.strip()
    if question:
        options = {o['emoji']: o['label'] for o in survey.get('options', [])}
        if answer not in options:
            raise GameError('Select a feedback emoji.')
        label = options[answer]
    elif answer:
        raise GameError('Unexpected emoji response.')
    if prompt and (not question) and (not suggestion):
        raise GameError('Enter a written response.')
    if not prompt and suggestion:
        raise GameError('Unexpected written response.')
    return (question or prompt, answer, label, suggestion)

# Handle one dashboard or player action in a SQL transaction.
def execute(data, manifest):
    action = required_text(data, 'action')
    game = valid_id(data, 'gameSlug', 200)
    session_id = valid_id(data, 'sessionId')
    stations = manifest.get(game)
    if stations is None:
        raise GameError('Game is not currently published.', 404)
    with transaction() as cursor:
        if action == 'registerTeam':
            register(cursor, data, session_id, game, stations)
            return {}
        if action in ('read', 'emailSummary', 'endSession', 'archiveTeam', 'deleteTeam', 'assign') or (action == 'done' and 'hostToken' in data):
            row = check_host(
                cursor,
                data,
                session_id,
                game,
                allow_ended=action in ('read', 'emailSummary', 'endSession'),
            )
            if action in ('read', 'emailSummary'):
                return read_session(cursor, session_id, include_archived=action == 'emailSummary')
            if action == 'endSession':
                cursor.execute(
                    'UPDATE dbo.game_sessions SET ended_at=COALESCE(ended_at,SYSUTCDATETIME()) WHERE session_id=?',
                    session_id,
                )
                return {}
        elif action == 'done':
            row = get_session(cursor, session_id, game)
            if not row or row.game_slug != game or row.ended_at:
                raise GameError('Session unavailable.', 403)
        else:
            raise GameError('Unknown action.')
        team_id = valid_id(data, 'teamId')
        team_row = get_team(cursor, session_id, team_id)
        # Archive instead of deleting teams or their survey responses.
        if action in ('archiveTeam', 'deleteTeam'):
            cursor.execute(
                'UPDATE dbo.teams SET archived=1 WHERE session_id=? AND team_id=?',
                session_id,
                team_id,
            )
            return {}
        if team_row.archived:
            raise GameError('Team is archived.', 409)
        station = valid_id(data, 'stationId', 200)
        if station not in stations:
            raise GameError('Station not published.', 404)
        current = next_station(cursor, session_id, team_id)
        if action == 'assign':
            if not current or current.station_id != station:
                raise GameError('Only the next station may be assigned.', 409)
            if current.status == 'pending':
                cursor.execute(
                    "UPDATE dbo.team_stations SET status='assigned' WHERE session_id=? AND team_id=? AND station_id=?",
                    session_id,
                    team_id,
                    station,
                )
            return {}
        # The host can manually complete a station; players need a valid token.
        manual = 'hostToken' in data
        if not manual and (not tokens_match(team_row.token_hash, hash_token(data, 'token'))):
            raise GameError('Invalid team token.', 403)
        previous = cursor.execute(
            'SELECT status FROM dbo.team_stations WHERE session_id=? AND team_id=? AND station_id=?',
            session_id,
            team_id,
            station,
        ).fetchone()
        # A repeated Done request must not save duplicate feedback.
        if previous and previous.status == 'completed':
            return {}
        if not current or current.station_id != station or current.status != 'assigned':
            raise GameError('Station is not assigned.', 409)
        # Save the response and completion together so both succeed or both fail.
        if not manual:
            question, answer, label, suggestion = response_values(data, stations[station])
            if question or answer or suggestion:
                cursor.execute(
                    'INSERT dbo.responses(session_id,team_id,station_id,station_title,question,answer,answer_label,suggestion) VALUES (?,?,?,?,?,?,?,?)',
                    session_id,
                    team_id,
                    station,
                    stations[station]['title'],
                    question,
                    answer,
                    label,
                    suggestion,
                )
        cursor.execute(
            "UPDATE dbo.team_stations SET status='completed',completed_at=SYSUTCDATETIME() WHERE session_id=? AND team_id=? AND station_id=?",
            session_id,
            team_id,
            station,
        )
        return {}

# Verify access before serving a station page or any of its private assets.
def authorize_station(game, station, session_id, team_id, token):
    try:
        data = {'sessionId': session_id, 'teamId': team_id, 'token': token}
        valid_id(data, 'sessionId')
        valid_id(data, 'teamId')
        hashed = hash_token(data, 'token')
        with transaction() as cursor:
            row = get_session(cursor, session_id, game, lock=False)
            if not row or row.game_slug != game or row.ended_at:
                return False
            team_row = get_team(cursor, session_id, team_id)
            if team_row.archived or not tokens_match(team_row.token_hash, hashed):
                return False
            r = cursor.execute(
                'SELECT status FROM dbo.team_stations WHERE session_id=? AND team_id=? AND station_id=?',
                session_id,
                team_id,
                station,
            ).fetchone()
            return bool(r and r.status == 'assigned')
    except GameError:
        return False
