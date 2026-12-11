[CmdletBinding()]
param(
    [switch]$Sqlite,
    [ValidateRange(1024, 65535)]
    [int]$Port = 8000
)

$ErrorActionPreference = 'Stop'
$originalDatabaseUrl = $env:BOLE_DATABASE_URL
$originalModulePath = $env:PYTHONPATH
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $python -PathType Leaf) -or
        -not (Test-Path -LiteralPath '.venv/Lib/site-packages/sqlalchemy' -PathType Container)) {
        $python = Get-Command python -CommandType Application | Select-Object -First 1 -ExpandProperty Source
        $projectModules = Join-Path $PSScriptRoot '.local\python'
        if (Test-Path -LiteralPath $projectModules -PathType Container) {
            $env:PYTHONPATH = if ($originalModulePath) {
                "$projectModules;$originalModulePath"
            } else {
                $projectModules
            }
        }
    }
    if (-not (Test-Path -LiteralPath 'frontend/dist/index.html' -PathType Leaf)) {
        throw 'Build the frontend first: npm.cmd --prefix frontend run build'
    }
    if ($Sqlite) {
        New-Item -ItemType Directory -Path '.local' -Force | Out-Null
        $env:BOLE_DATABASE_URL = 'sqlite:///.local/bole-seek.sqlite3'
    }
    & $python -m backend.init_db
    if ($LASTEXITCODE -ne 0) { throw 'Database initialization failed. Check the database connection.' }
    & $python -m uvicorn backend.main:app --host 127.0.0.1 --port $Port
    if ($LASTEXITCODE -ne 0) { throw 'The local server failed to start.' }
}
finally {
    $env:BOLE_DATABASE_URL = $originalDatabaseUrl
    $env:PYTHONPATH = $originalModulePath
    Pop-Location
}
