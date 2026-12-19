$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '../../rebuild')
$env:PATH = "$PWD\.tools\pdm\Scripts;$PWD\.venv\Scripts;$env:PATH"
$env:PDM_CHECK_UPDATE = 'false'
$env:PGCONNECT_TIMEOUT = '5'
$env:PLAYWRIGHT_BROWSERS_PATH = "$PWD\.tools\browsers"
$probe = @"
import os, dotenv, psycopg
dotenv.load_dotenv('.env')
keys = ('ENVIRONMENT','DB_NAME','DB_USER','DB_HOST','DB_PORT')
expected = ('development','optics_rebuild_dev','optics_rebuild_owner','127.0.0.1','55432')
if tuple(os.getenv('OSM_REBUILD_'+key) for key in keys) != expected:
    raise SystemExit('Unexpected database configuration. Stopping.')
try:
    with psycopg.connect(host=expected[3], port=55432, dbname=expected[1], user=expected[2],
                         password=os.environ['OSM_REBUILD_DB_PASSWORD'], connect_timeout=5) as db:
        if db.execute("SELECT 1 FROM pg_database WHERE datname='test_optics_rebuild_dev'").fetchone():
            raise SystemExit('Test database already exists. Review it before running --noinput.')
except psycopg.Error as exc:
    raise SystemExit('Local database probe failed: '+type(exc).__name__)
"@
foreach ($suite in 'test','test-browser') {
    $probe | & .\.venv\Scripts\python.exe -
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    & .\.tools\pdm\Scripts\pdm.exe run $suite
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
