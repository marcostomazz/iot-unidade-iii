param([switch] $CriarInstancia, [switch] $ParearInstancia, [switch] $ConfigurarGroq,
      [switch] $ConfigurarElevenLabs)

$ErrorActionPreference = 'Stop'
$destination = Join-Path $PSScriptRoot '.env'

function Read-LocalSecret([string] $Prompt) {
    $secureValue = Read-Host $Prompt -AsSecureString
    $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureValue)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        $secureValue.Dispose()
    }
}

if ($ConfigurarElevenLabs) {
    $elevenPath = Join-Path $PSScriptRoot '.env.elevenlabs'
    if (Test-Path -LiteralPath $elevenPath) { throw 'Já existe um .env.elevenlabs. Edite o arquivo para atualizar a configuração.' }
    $voiceId = (Read-Host 'Voice ID da ElevenLabs').Trim()
    if ($voiceId -notmatch '^[a-zA-Z0-9]+$') { throw 'Informe apenas o Voice ID.' }
    $elevenKey = Read-LocalSecret 'Chave da API ElevenLabs (entrada oculta)'
    if ($elevenKey -notmatch '^[a-zA-Z0-9_-]+$') { throw 'Informe apenas o valor da chave.' }
    @("ELEVENLABS_API_KEY=$elevenKey", "ELEVENLABS_VOICE_ID=$voiceId", 'WHATSAPP_VOICE_ENABLED=true') |
        Set-Content -LiteralPath $elevenPath -Encoding utf8NoBOM
    Remove-Variable elevenKey
    Write-Host 'Configuração de voz salva localmente. Recrie apenas o serviço unidade3 para ativar.'
    return
}

if ($ConfigurarGroq) {
    $groqPath = Join-Path $PSScriptRoot '.env.groq'
    if (Test-Path -LiteralPath $groqPath) { throw 'Já existe um .env.groq. Edite o arquivo para atualizar a chave.' }
    $groqKey = Read-LocalSecret 'Chave da API Groq (entrada oculta)'
    if ($groqKey -notmatch '^gsk_[a-zA-Z0-9_-]+$') { throw 'Informe somente a chave da API Groq, iniciada por gsk_.' }
    @("GROQ_API_KEY=$groqKey", 'GROQ_MODEL=openai/gpt-oss-120b') |
        Set-Content -LiteralPath $groqPath -Encoding utf8NoBOM
    Remove-Variable groqKey
    Write-Host 'Chave Groq gravada localmente. Avise no chat para testar.'
    return
}

function Connect-LocalInstance([string] $BaseUrl, [string] $Token, [string] $Phone) {
    $headers = @{ token = $Token }
    $current = Invoke-RestMethod -Uri "$BaseUrl/instance/status" -Headers $headers -TimeoutSec 20
    if ($current.status.connected -eq $true -or $current.instance.status -eq 'connected') {
        Write-Host 'WhatsApp já está conectado à instância.'
        return
    }
    $connectionRequest = @{
        Uri = "$BaseUrl/instance/connect"; Method = 'Post'; Headers = $headers
        ContentType = 'application/json'; Body = (@{ phone = $Phone } | ConvertTo-Json -Compress)
        TimeoutSec = 25; MaximumRedirection = 0
    }
    $response = Invoke-RestMethod @connectionRequest
    $pairCode = $response.instance.paircode
    if (!$pairCode) {
        $current = Invoke-RestMethod -Uri "$BaseUrl/instance/status" -Headers $headers -TimeoutSec 20
        $pairCode = $current.instance.paircode
    }
    if (!$pairCode) {
        Write-Host 'Código indisponível nesta resposta. Abra a instância iot-unidade3 no painel da Uazapi para parear.'
        return
    }
    Write-Host "Código de pareamento mostrado somente aqui: $pairCode"
    Write-Host 'No WhatsApp do número do bot, abra Aparelhos conectados > Conectar aparelho > Conectar com número de telefone.'
    while ($true) {
        $action = Read-Host 'Após concluir no telefone, pressione Enter. Digite sair para verificar depois'
        if ($action -eq 'sair') { return }
        $current = Invoke-RestMethod -Uri "$BaseUrl/instance/status" -Headers $headers -TimeoutSec 20
        if ($current.status.connected -eq $true -or $current.instance.status -eq 'connected') {
            Write-Host 'WhatsApp conectado. Avise no chat para continuar com o webhook.'
            return
        }
        Write-Host 'A Uazapi ainda não confirmou a conexão.'
    }
}

if ($ParearInstancia) {
    if (!(Test-Path -LiteralPath $destination)) { throw 'Cadastre a instância local antes de parear.' }
    $saved = ConvertFrom-StringData -StringData (Get-Content -LiteralPath $destination -Raw)
    $phone = (Read-Host 'Número do WhatsApp que vai ser o bot, só dígitos com DDI').Trim()
    if ($phone -notmatch '^[1-9][0-9]{7,14}$') { throw 'Número inválido.' }
    if ($phone -in ($saved.ALLOWED_NUMBERS -split ',')) { throw 'Use um número do bot distinto dos números de teste.' }
    Connect-LocalInstance $saved.UAZAPI_URL $saved.UAZAPI_TOKEN $phone
    return
}

if (Test-Path -LiteralPath $destination) {
    throw 'Já existe um .env da Unidade III. Edite esse arquivo para preservar sua configuração atual.'
}

$uazapiUrl = (Read-Host 'URL HTTPS base da instância Uazapi').Trim().TrimEnd('/')
if ($uazapiUrl -notmatch '^https://[a-zA-Z0-9.-]+(:[0-9]+)?$') {
    throw 'Informe somente a URL HTTPS base, sem rota ou parâmetros.'
}
$uazapiToken = ''
$botPhone = ''
if ($CriarInstancia) {
    $botPhone = (Read-Host 'Número do WhatsApp que vai ser o bot, só dígitos com DDI').Trim()
    if ($botPhone -notmatch '^[1-9][0-9]{7,14}$') { throw 'Número inválido.' }
} else {
    $uazapiToken = Read-LocalSecret 'Token da instância Uazapi (entrada oculta)'
}
if (!$CriarInstancia -and $uazapiToken -notmatch '^[a-zA-Z0-9_.~-]+$') {
    throw 'Confira o token. Cole apenas o valor, sem aspas ou prefixos.'
}
$allowed = @((Read-Host 'Números autorizados, apenas dígitos com DDI, separados por vírgula').Split(',') |
    ForEach-Object { $_.Trim() } | Select-Object -Unique)
if (!$allowed.Count -or @($allowed | Where-Object { $_ -notmatch '^[1-9][0-9]{7,14}$' }).Count) {
    throw 'Use números em formato internacional, sem espaços ou símbolos.'
}
if ($CriarInstancia -and $botPhone -in $allowed) {
    throw 'Use um número do bot distinto dos números que vão enviar comandos ou receber alertas.'
}
$alert = (Read-Host "Número que recebe o alerta (Enter para $($allowed[0]))").Trim()
if (!$alert) { $alert = $allowed[0] }
if ($alert -notin $allowed) {
    throw 'O número do alerta precisa estar na lista autorizada.'
}
if ($CriarInstancia) {
    $adminToken = Read-LocalSecret 'Token administrativo da Uazapi (entrada oculta)'
    if (!$adminToken) { throw 'O token administrativo é necessário para criar a instância.' }
    try {
        $creation = @{
            Uri = "$uazapiUrl/instance/create"; Method = 'Post'; Headers = @{ admintoken = $adminToken }
            ContentType = 'application/json'; Body = '{"name":"iot-unidade3"}'
            MaximumRedirection = 0; TimeoutSec = 25
        }
        $created = Invoke-RestMethod @creation
        $uazapiToken = $created.token
        if (!$uazapiToken) { $uazapiToken = $created.instance.token }
    } finally {
        Remove-Variable adminToken,creation -ErrorAction SilentlyContinue
    }
    if ($uazapiToken -notmatch '^[a-zA-Z0-9_.~-]+$') {
        throw 'A resposta de criação não continha um token utilizável. Confira a instância iot-unidade3 no painel Uazapi.'
    }
    Write-Host 'Instância iot-unidade3 criada.'
}

@(
    'WHATSAPP_ENABLED=false'
    "UAZAPI_URL=$uazapiUrl"
    "UAZAPI_TOKEN=$uazapiToken"
    "ALLOWED_NUMBERS=$($allowed -join ',')"
    "ALERT_NUMBER=$alert"
    'ACTUATOR_MODE=simulation'
) | Set-Content -LiteralPath $destination -Encoding utf8NoBOM
Write-Host 'Credenciais gravadas. O envio externo está desativado até a configuração do webhook.'
if ($CriarInstancia) {
    Connect-LocalInstance $uazapiUrl $uazapiToken $botPhone
}
