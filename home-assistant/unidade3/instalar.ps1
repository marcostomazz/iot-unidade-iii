$ErrorActionPreference = 'Stop'
$compose = @('-f', (Join-Path $PSScriptRoot '../compose.yaml'),
             '-f', (Join-Path $PSScriptRoot '../compose.unidade3.yaml'))

function Invoke-Compose {
    docker compose @compose @args
    if ($LASTEXITCODE -ne 0) {
        throw ('Docker Compose falhou: ' + ($args -join ' '))
    }
}

Invoke-Compose up -d
Invoke-Compose exec -T homeassistant mkdir -p /tmp/unidade3-instalar
foreach ($file in @('ha-package.yaml', 'dashboard.yaml', 'install_ha.py')) {
    Invoke-Compose cp (Join-Path $PSScriptRoot $file) "homeassistant:/tmp/unidade3-instalar/$file"
}
Invoke-Compose exec -T homeassistant python /tmp/unidade3-instalar/install_ha.py
Invoke-Compose restart homeassistant
