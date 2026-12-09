-- The setup identity creates this user once. The web app uses its own identity
-- for normal database operations, without administrator privileges.
-- Create a database user for the web app identity, not a password.
-- SQLCMD receives the identity's client ID from the Bicep setup script.
DECLARE @clientId uniqueidentifier = '$(RuntimeClientId)';
DECLARE @sid binary(16) = CONVERT(binary(16), @clientId);
IF DATABASE_PRINCIPAL_ID(N'game-runtime') IS NULL
BEGIN
    DECLARE @command nvarchar(max) = N'CREATE USER [game-runtime] WITH SID = '
        + CONVERT(varchar(34), @sid, 1) + N', TYPE = E;';
    EXEC (@command);
END;
-- Fail safely if this name belongs to a different identity.
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'game-runtime' AND sid = @sid)
    THROW 50001, 'Runtime identity changed. Review the database user before continuing.', 1;
-- Grant only the operations needed by the application.
GRANT SELECT, INSERT, UPDATE ON dbo.game_sessions TO [game-runtime];
GRANT SELECT, INSERT, UPDATE ON dbo.teams TO [game-runtime];
GRANT SELECT, INSERT, UPDATE ON dbo.team_stations TO [game-runtime];
GRANT SELECT, INSERT ON dbo.responses TO [game-runtime];
