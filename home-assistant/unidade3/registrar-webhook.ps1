param([Parameter(Mandatory)][string] $WebhookUrl)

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
$body = @{
    action = 'add'
    enabled = $true
    url = $WebhookUrl
    events = @('messages')
    excludeMessages = @('wasSentByApi','fromMeYes','isGroupYes')
    addUrlEvents = $false
    addUrlTypesMessages = $false
} | ConvertTo-Json -Compress
$request = @{
    Uri = "$baseUrl/webhook"; Method = 'Post'; Headers = $headers; Body = $body
    ContentType = 'application/json'; TimeoutSec = 25; MaximumRedirection = 0
}
$result = @(Invoke-RestMethod @request)
if (!@($result | Where-Object { $_.url -eq $WebhookUrl -and $_.enabled }).Count) {
    throw 'A Uazapi não confirmou o novo destino.'
}
Write-Host 'Webhook do projeto cadastrado, com filtro para mensagens recebidas em chats individuais.'
