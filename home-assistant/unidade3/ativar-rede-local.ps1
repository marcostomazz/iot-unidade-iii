param([string] $Ip)

$ErrorActionPreference = 'Stop'
if (-not $Ip) {
    $addresses = @(Get-NetIPConfiguration | Where-Object IPv4DefaultGateway |
        ForEach-Object { $_.IPv4Address.IPAddress } | Sort-Object -Unique)
    if ($addresses.Count -ne 1) {
        throw 'Confira o IPv4 da rede doméstica com ipconfig e passe -Ip SEU_IPV4.'
    }
    $Ip = $addresses[0]
}

$assigned = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $Ip -ErrorAction SilentlyContinue
if (-not $assigned -or $Ip.StartsWith('127.')) {
    throw 'Informe um IPv4 atribuído a este computador na rede local.'
}

$previousIp = $env:HA_LAN_IP
$env:HA_LAN_IP = $Ip
try {
    docker compose -f (Join-Path $PSScriptRoot '../compose.yaml') `
        -f (Join-Path $PSScriptRoot '../compose.unidade3.yaml') `
        -f (Join-Path $PSScriptRoot '../compose.lan.yaml') up -d --no-deps homeassistant
    if ($LASTEXITCODE -ne 0) { throw 'Falha ao publicar a porta do Home Assistant na rede local.' }
    Write-Host "Endereço interno no Home Assistant Companion: http://${Ip}:8123"
    Write-Host "Painel: http://${Ip}:8123/unidade-iii/dispositivos"
} finally {
    $env:HA_LAN_IP = $previousIp
}
