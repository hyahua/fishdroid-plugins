param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Paths
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and
    $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -like 'IAsyncOperation*'
})[0]

function Await-WinRT($Operation, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($Operation))
    try { $netTask.Wait(-1) | Out-Null } catch { throw $_.Exception.GetBaseException().Message }
    return $netTask.Result
}

$language = New-Object Windows.Globalization.Language 'zh-Hans-CN'
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if ($null -eq $engine) {
    throw 'Windows Simplified Chinese OCR is not available.'
}

$results = @()
foreach ($path in $Paths) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw ('OCR image not found: ' + $path)
    }

    $file = [System.IO.File]::OpenRead($path)
    $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($file)
    $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8, [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $ocr = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

    $lines = @()
    foreach ($line in $ocr.Lines) {
        $words = @()
        foreach ($word in $line.Words) {
            $words += [pscustomobject]@{
                text = [string]$word.Text
                x = [double]$word.BoundingRect.X
                y = [double]$word.BoundingRect.Y
                width = [double]$word.BoundingRect.Width
                height = [double]$word.BoundingRect.Height
            }
        }
        $lines += [pscustomobject]@{
            text = [string]$line.Text
            words = $words
        }
    }

    $results += [pscustomobject]@{
        path = [string]$path
        width = [int]$bitmap.PixelWidth
        height = [int]$bitmap.PixelHeight
        text = [string]$ocr.Text
        lines = $lines
    }

    $stream.Dispose()
    $bitmap.Dispose()
}

ConvertTo-Json -InputObject $results -Depth 10 -Compress


