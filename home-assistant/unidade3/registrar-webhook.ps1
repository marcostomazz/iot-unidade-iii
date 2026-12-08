param([Parameter(Mandatory)][string] $WebhookUrl, [switch] $RenovarTunelTemporario)

$ErrorActionPreference = 'Stop'
if ($WebhookUrl -notmatch '^https://[a-zA-Z0-9.-]+(:[0-9]+)?/webhook/uazapi$') {
    throw 'Informe a URL HTTPS completa do webhook, com /webhook/uazapi.'
}
$envPath = Join-Path $PSScriptRoot '.env'
$config = ConvertFrom-StringData -StringData (Get-Content -LiteralPath $envPath -Raw)
if ($config.UAZAPI_URL -notmatch '^https://[a-zA-Z0-9.-]+(:[0-9]+)?$' -or !$config.UAZAPI_TOKEN) {
    throw 'O .env precisa ter a URL base e o token da instância Uazapi.'
}
$headers = @{ token = $config.UAZAPI_TOKEN }
$baseUrl = $config.UAZAPI_URL
$status = Invoke-RestMethod -Uri "$baseUrl/instance/status" -Headers $headers -TimeoutSec 20 -MaximumRedirection 0
if ($status.status.connected -ne $true -and $status.instance.status -ne 'connected') {
    throw 'O número precisa concluir o pareamento no WhatsApp. Aguarde a instância aparecer como conectada.'
}

$hooks = @(Invoke-RestMethod -Uri "$baseUrl/webhook" -Headers $headers -TimeoutSec 20 -MaximumRedirection 0)
$installed = @($hooks | Where-Object { $_.url -eq $WebhookUrl -and $_.enabled -and 'messages' -in $_.events })
if ($installed.Count) {
    Write-Host 'A Uazapi já está configurada para esse webhook.'
    return
}
$settings = @{
    action = 'add'
    enabled = $true
    url = $WebhookUrl
    events = @('messages')
    excludeMessages = @('wasSentByApi','fromMeYes','isGroupYes')
    addUrlEvents = $false
    addUrlTypesMessages = $false
}
if ($RenovarTunelTemporario) {
    if ($WebhookUrl -notmatch '^https://[a-z0-9-]+\.trycloudflare\.com/webhook/uazapi$') {
        throw 'A renovação automática só é válida para o túnel temporário da Cloudflare.'
    }
    $previous = @($hooks | Where-Object {
        $_.url -match '^https://[a-z0-9-]+\.trycloudflare\.com/webhook/uazapi$' -and
        @($_.events).Count -eq 1 -and 'messages' -in $_.events
    })
    if ($previous.Count -gt 1 -or ($previous.Count -eq 1 -and !$previous[0].id)) {
        throw 'Há mais de um webhook temporário ou falta o ID. Confira os destinos antes de substituir.'
    }
    if ($previous.Count -eq 1) {
        $settings.action = 'update'
        $settings.id = $previous[0].id
    }
}
$body = $settings | ConvertTo-Json -Compress
$request = @{
    Uri = "$baseUrl/webhook"; Method = 'Post'; Headers = $headers; Body = $body
    ContentType = 'application/json'; TimeoutSec = 25; MaximumRedirection = 0
}
$result = @(Invoke-RestMethod @request)
if (!@($result | Where-Object { $_.url -eq $WebhookUrl -and $_.enabled }).Count) {
    throw 'A Uazapi não confirmou o novo destino.'
}
Write-Host 'Webhook do projeto cadastrado, com filtro para mensagens recebidas em chats individuais.'
