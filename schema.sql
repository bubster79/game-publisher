-- Run on the game database using the Microsoft Entra administrator account.
-- Running this script again preserves existing data. Future database structure changes require migrations.
SET XACT_ABORT ON;
BEGIN TRANSACTION;
-- A game session has one host and can contain several teams.
IF OBJECT_ID('dbo.game_sessions','U') IS NULL
CREATE TABLE dbo.game_sessions (
    session_id varchar(80) NOT NULL PRIMARY KEY,
    game_slug varchar(200) NOT NULL,
    host_hash binary(32) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    ended_at datetime2 NULL
);
-- Store team details and archive teams to preserve game history.
IF OBJECT_ID('dbo.teams','U') IS NULL
CREATE TABLE dbo.teams (
    session_id varchar(80) NOT NULL,
    team_id varchar(80) NOT NULL,
    team_name nvarchar(60) NOT NULL,
    token_hash binary(32) NOT NULL,
    archived bit NOT NULL DEFAULT 0,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_teams PRIMARY KEY(session_id,team_id),
    CONSTRAINT UQ_team_name UNIQUE(session_id,team_name),
    CONSTRAINT FK_team_session FOREIGN KEY(session_id) REFERENCES dbo.game_sessions(session_id)
);
IF COL_LENGTH('dbo.teams','archived') IS NULL
ALTER TABLE dbo.teams ADD archived bit NOT NULL DEFAULT 0;
-- Store each team’s station order and completion status.
IF OBJECT_ID('dbo.team_stations','U') IS NULL
CREATE TABLE dbo.team_stations (
    session_id varchar(80) NOT NULL,
    team_id varchar(80) NOT NULL,
    station_id varchar(200) NOT NULL,
    sequence_no int NOT NULL CHECK(sequence_no>=0),
    status varchar(12) NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','assigned','completed')),
    completed_at datetime2 NULL,
    CONSTRAINT PK_team_stations PRIMARY KEY(session_id,team_id,station_id),
    CONSTRAINT UQ_station_order UNIQUE(session_id,team_id,sequence_no),
    CONSTRAINT FK_station_team FOREIGN KEY(session_id,team_id) REFERENCES dbo.teams(session_id,team_id) ON DELETE CASCADE
);
-- A team may have only one assigned station at a time.
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name='UX_one_assigned' AND object_id=OBJECT_ID('dbo.team_stations'))
CREATE UNIQUE INDEX UX_one_assigned ON dbo.team_stations(session_id,team_id) WHERE status='assigned';
-- Store emoji and written feedback for each completed station.
IF OBJECT_ID('dbo.responses','U') IS NULL
CREATE TABLE dbo.responses (
    session_id varchar(80) NOT NULL,
    team_id varchar(80) NOT NULL,
    station_id varchar(200) NOT NULL,
    station_title nvarchar(500) NOT NULL,
    question nvarchar(2000) NOT NULL,
    answer nvarchar(100) NOT NULL,
    answer_label nvarchar(300) NOT NULL,
    suggestion nvarchar(max) NOT NULL,
    created_at datetime2 NOT NULL DEFAULT SYSUTCDATETIME(),
    CONSTRAINT PK_responses PRIMARY KEY(session_id,team_id,station_id),
    CONSTRAINT FK_response_station FOREIGN KEY(session_id,team_id,station_id) REFERENCES dbo.team_stations(session_id,team_id,station_id) ON DELETE CASCADE
);
COMMIT;
